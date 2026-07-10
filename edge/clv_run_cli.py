"""CLI: score last night's picks against their closing lines (CLV, Build: clv).

Run:  python -m edge.clv_run_cli

Requires AIRTABLE_API_KEY + BLOB_READ_WRITE_TOKEN (and optionally AIRTABLE_BASE_ID /
AIRTABLE_PICKS_TABLE_ID). Looks back 3 ET days so a missed night self-heals; writes are
fill-empty-only so re-runs are idempotent. Fails loudly (non-zero) on unexpected errors.
Behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE (see README)."""
import os
import sys
from datetime import datetime, timedelta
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


if __name__ == "__main__":
    sys.exit(main())
