"""CLI: retro-backtest the model's archived closing leans vs real box scores.

Run:  python -m edge.backtest_run_cli          (CI via backtest.yml; needs
BLOB_READ_WRITE_TOKEN + statsapi access)

Grades every archived slate date: downloads all lines/ snapshots, takes each
prop's closing state per date, fetches that date's final boxscores once, joins
by name, and writes the report artifact to docs/backtests/. Reads history —
changes nothing."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

from edge.backtest import closing_by_date, backtest_report, format_report
from edge.clv_run_cli import list_snapshot_paths
from edge.data.mlb import fetch_schedule_raw, fetch_boxscore, parse_boxscore_stats

CAVEATS = [
    "Graded vs CLOSING snapshot lines, not pick-time lines.",
    "Props pulled early (scratches) grade only if the player appears in a final boxscore.",
    "Name-keyed join; name_misses in the report counts rows dropped by name variants.",
    "Buckets under n=30 are noise — read the [small] tags.",
]


def day_stats(date):
    """One name-keyed stats map per date, from every FINAL game's boxscore."""
    stats = {}
    for d in fetch_schedule_raw(date).get("dates", []):
        for g in d.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") != "Final":
                continue
            try:
                stats.update(parse_boxscore_stats(fetch_boxscore(g["gamePk"])))
            except Exception as e:
                print(f"  boxscore {g.get('gamePk')} failed: {e}")
    return stats


def main():
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    by_path = list_snapshot_paths(token)
    print(f"{len(by_path)} archived snapshots")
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
        print("0 slate dates — nothing to grade")
        return
    print(f"{len(closing)} slate dates: {min(closing)}..{max(closing)}")

    stats_by_date = {}
    for date in sorted(closing):
        stats_by_date[date] = day_stats(date)
        print(f"  {date}: {len(stats_by_date[date])} players with final stats")

    rep = backtest_report(closing, stats_by_date)
    text = format_report(rep)
    print("\n" + text)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    outdir = Path("docs/backtests")
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / f"{today}-model-backtest.json").write_text(
        json.dumps({"caveats": CAVEATS, **rep}, indent=1), encoding="utf-8")
    (outdir / f"{today}-model-backtest.md").write_text(
        f"# Model backtest — {today}\n\n```\n{text}\n```\n\n## Caveats\n"
        + "\n".join(f"- {c}" for c in CAVEATS) + "\n", encoding="utf-8")
    print(f"\nwrote docs/backtests/{today}-model-backtest.[json|md]")


if __name__ == "__main__":
    main()
