"""CLI: score last night's picks against their closing lines (CLV, Build: clv).

Run:  python -m edge.clv_run_cli

Requires SUPABASE_URL + SUPABASE_KEY + BLOB_READ_WRITE_TOKEN. Looks back 3 ET days so a
missed night self-heals; writes are fill-empty-only (get_unscored returns only rows whose
closing_captured_at IS NULL) so re-runs are idempotent. Fails loudly (non-zero) on
unexpected errors. Behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE (see README)."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from edge.clv import snapshot_paths_for_dates, score_pending
from edge.pick_store import open_picks_store

BLOB_LIST_URL = "https://blob.vercel-storage.com"


def target_dates(lookback=3):
    """The last `lookback` ET slate dates ending yesterday (the job runs ~4am ET)."""
    today = datetime.now(ZoneInfo("America/New_York")).date()
    return [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(lookback, 0, -1)]


def list_snapshot_paths(token, prefix="lines/"):
    """All blob pathnames under `prefix`, with their public URLs, following the
    cursor. Defaults to lines/ (the CLV snapshots); the calibration CLI passes
    ev/archive/ to list the archived EV boards through the same auth + paging."""
    paths, cursor = {}, None
    while True:
        params = {"prefix": prefix, "limit": "1000"}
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
    """Supabase-backed PicksStore for the CLV job (get_unscored / write / won_lost_picks)."""
    return open_picks_store()


def main():
    blob_token = os.environ["BLOB_READ_WRITE_TOKEN"]
    store = open_picks_table()

    dates = target_dates()
    by_path = list_snapshot_paths(blob_token)
    wanted = snapshot_paths_for_dates(list(by_path), set(dates))
    print(f"Dates {dates[0]}..{dates[-1]}: {len(wanted)} snapshots")

    snapshots = []
    for path in wanted:
        r = requests.get(by_path[path], timeout=60)
        r.raise_for_status()
        snapshots.append(r.json())

    summary = score_pending(store, dates, snapshots)
    print(f"Scored: {summary['scored']}  "
          f"No closing line yet: {summary['pending']}  "
          f"Skipped (no line): {summary['skipped']}")

    # Nightly scorecard: the skill's own graded record, sliced the ways it reasons.
    # Rides this job (Supabase creds already in hand); fully fail-soft so a scorecard
    # hiccup can never fail the CLV run.
    try:
        from edge.scorecard import build_scorecard
        graded = store.won_lost_picks()
        sc = build_scorecard(graded)
        sc["generated_at"] = datetime.now(timezone.utc).isoformat()
        with open("scorecard.json", "w", encoding="utf-8") as f:
            json.dump(sc, f)
        print(f"scorecard: {sc['decided']} decided picks")
    except Exception as e:
        print(f"scorecard build failed ({e}) — skipping publish")


if __name__ == "__main__":
    sys.exit(main())
