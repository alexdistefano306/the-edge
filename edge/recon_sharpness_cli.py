"""CLI: sharpness-test captured app prices against a LIVE sharp consensus.

Run:  python -m edge.recon_sharpness_cli tests/fixtures/recon/<app>_rows.json

The input file holds normalized book rows captured during recon:
[{"book": "<app>", "player": ..., "prop_type": ..., "line": ...,
  "over_american": ..., "under_american": ...}, ...] for MLB and/or WNBA props.
Prints the spec's verdict (median gap < 0.015 over >= 50 two-sided overlaps)."""
import json
import sys

from edge.anchor import sharpness_report
from edge.ev import consensus
from edge.data.fanduel import fetch_fd_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.leagues import LEAGUES


def sharp_rows(league_keys=("mlb", "wnba")):
    rows = []
    for key in league_keys:
        cfg = LEAGUES[key]
        if cfg.get("pinnacle_league"):
            rows += fetch_pinnacle_props(cfg["pinnacle_league"])
        fd = cfg.get("fd")
        if fd:
            rows += fetch_fd_props(event_type=fd["event_type"], tabs=fd["tabs"],
                                   competition_ids=fd.get("competition_ids"),
                                   market_style=fd.get("market_style", "player-dash-stat"),
                                   within_hours=fd.get("within_hours"))
    return rows


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        app_rows = json.load(f)
    report = sharpness_report(consensus(app_rows, keep_by_book=True),
                              consensus(sharp_rows()))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
