"""CLI: rebuild training.sqlite from the archives (canonical copy lives on Blob).

Run:  python -m edge.dataset_run_cli   (CI via dataset.yml; needs BLOB_READ_WRITE_TOKEN)"""
import json
import os

import requests

from edge.backtest import closing_by_date
from edge.backtest_run_cli import day_stats
from edge.clv_run_cli import list_snapshot_paths
from edge.dataset import training_rows, write_sqlite, manifest


def main():
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    by_path = list_snapshot_paths(token)
    snaps = []
    for path in sorted(by_path):
        try:
            r = requests.get(by_path[path], timeout=60)
            r.raise_for_status()
            snaps.append((path, r.json()))
        except Exception as e:
            print(f"  snapshot {path} failed: {e}")
    print(f"{len(snaps)}/{len(by_path)} snapshots downloaded")
    closing = closing_by_date(snaps)
    if not closing:
        print("0 slate dates — nothing to build")
        print("manifest:", json.dumps(manifest([])))
        return
    stats_by_date = {d: day_stats(d) for d in sorted(closing)}
    rows = training_rows(closing, stats_by_date)
    write_sqlite(rows, "training.sqlite")
    print("manifest:", json.dumps(manifest(rows)))


if __name__ == "__main__":
    main()
