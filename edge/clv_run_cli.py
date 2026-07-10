"""CLI: score last night's picks against their closing lines (CLV, Build: clv).

Run:  python -m edge.clv_run_cli

Requires AIRTABLE_API_KEY + BLOB_READ_WRITE_TOKEN (and optionally AIRTABLE_BASE_ID /
AIRTABLE_PICKS_TABLE_ID). Looks back 3 ET days so a missed night self-heals; writes are
fill-empty-only so re-runs are idempotent. Fails loudly (non-zero) on unexpected errors.
Behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE (see README)."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from edge.airtable import BASE_ID, TABLE_ID
from edge.bets import BETS_TABLE_ID
from edge.bets_fields import ensure_feed_field
from edge.clv import snapshot_paths_for_dates, PicksClvClient, score_pending
from edge.clv_fields import ensure_clv_fields, ensure_decision_fields

BLOB_LIST_URL = "https://blob.vercel-storage.com"


def target_dates(lookback=3):
    """The last `lookback` ET slate dates ending yesterday (the job runs ~4am ET)."""
    today = datetime.now(ZoneInfo("America/New_York")).date()
    return [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(lookback, 0, -1)]


def list_snapshot_paths(token):
    """All blob pathnames under lines/, with their public URLs, following the cursor."""
    paths, cursor = {}, None
    while True:
        params = {"prefix": "lines/", "limit": "1000"}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(BLOB_LIST_URL, params=params,
                         headers={"authorization": f"Bearer {token}"}, timeout=60)
        r.raise_for_status()
        body = r.json()
        for b in body.get("blobs", []):
            paths[b["pathname"]] = b["url"]
        if not body.get("hasMore"):
            return paths
        cursor = body.get("cursor")


def open_picks_table():
    from pyairtable import Table
    key = os.environ["AIRTABLE_API_KEY"]
    base = os.environ.get("AIRTABLE_BASE_ID", BASE_ID)
    table = os.environ.get("AIRTABLE_PICKS_TABLE_ID", TABLE_ID)
    return Table(key, base, table)


def _decision_field_ids(api_key, base_id, table_id, http=requests):
    """The three decision-field IDs from the Picks schema, via the same Metadata API
    read pattern as edge/clv_fields. A later task needs these IDs and the CI run log is
    the only channel with API access, so the nightly job surfaces them. A field that
    isn't present maps to None."""
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    table = next((t for t in r.json().get("tables", []) if t.get("id") == table_id), None)
    by_name = {f["name"]: f["id"] for f in (table or {}).get("fields", [])}
    return {name: by_name.get(name) for name in ("Reveal Delta", "Model Agreement", "Data Gaps Hit")}


def main():
    api_key = os.environ["AIRTABLE_API_KEY"]
    blob_token = os.environ["BLOB_READ_WRITE_TOKEN"]
    base = os.environ.get("AIRTABLE_BASE_ID", BASE_ID)
    table_id = os.environ.get("AIRTABLE_PICKS_TABLE_ID", TABLE_ID)

    created = ensure_clv_fields(api_key, base, table_id)
    if created:
        print(f"Provisioned Picks fields: {', '.join(created)}")

    created_dec = ensure_decision_fields(api_key, base, table_id)
    if created_dec:
        print(f"Provisioned Picks fields: {', '.join(created_dec)}")

    try:
        ids = _decision_field_ids(api_key, base, table_id)
        print(f"decision field IDs: Reveal Delta={ids['Reveal Delta']} | "
              f"Model Agreement={ids['Model Agreement']} | Data Gaps Hit={ids['Data Gaps Hit']}")
    except Exception as e:
        print(f"decision field IDs unavailable ({e})")

    created_feed = ensure_feed_field(api_key, base, os.environ.get("AIRTABLE_BETS_TABLE_ID", BETS_TABLE_ID))
    if created_feed:
        print("Provisioned Bets field: Feed")

    dates = target_dates()
    by_path = list_snapshot_paths(blob_token)
    wanted = snapshot_paths_for_dates(list(by_path), set(dates))
    print(f"Dates {dates[0]}..{dates[-1]}: {len(wanted)} snapshots")

    snapshots = []
    for path in wanted:
        r = requests.get(by_path[path], timeout=60)
        r.raise_for_status()
        snapshots.append(r.json())

    summary = score_pending(PicksClvClient(open_picks_table()), dates, snapshots)
    print(f"Scored: {summary['scored']}  "
          f"No closing line yet: {summary['pending']}  "
          f"Skipped (no line): {summary['skipped']}")

    # Nightly scorecard: the skill's own graded record, sliced the ways it reasons.
    # Rides this job (Picks + Blob creds already in hand); fully fail-soft so a scorecard
    # hiccup can never fail the CLV run. pyairtable's .all() auto-paginates, so a full
    # season of graded picks is fetched in one call.
    try:
        from edge.scorecard import build_scorecard
        graded = open_picks_table().all(formula="OR({Result}='Win',{Result}='Loss')")
        sc = build_scorecard(graded)
        sc["generated_at"] = datetime.now(timezone.utc).isoformat()
        with open("scorecard.json", "w", encoding="utf-8") as f:
            json.dump(sc, f)
        print(f"scorecard: {sc['decided']} decided picks")
    except Exception as e:
        print(f"scorecard build failed ({e}) — skipping publish")


if __name__ == "__main__":
    sys.exit(main())
