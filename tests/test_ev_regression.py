"""Golden guard: ev_rows on a rich fixed scenario must stay byte-identical while
the cross-app tier machinery lands. Regenerate ONLY on a deliberate, reviewed
behavior change: python -m tests.test_ev_regression"""
import json
import os

from edge.ev import consensus, ev_rows

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "ev_golden.json")

# Exercises: two-sided consensus, one-sided fallback, exact match both platforms,
# line-gap translation, informational row, unmatched, no-breakeven exact match.
BOOK_ROWS = [
    {"book": "pinnacle", "player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "over_american": -120, "under_american": 100},
    {"book": "fanduel", "player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "over_american": -118, "under_american": -102},
    {"book": "fanduel", "player": "Juan Soto", "prop_type": "Total Bases", "line": 1.5, "over_american": -140, "under_american": 110},
    {"book": "pinnacle", "player": "Juan Soto", "prop_type": "Total Bases", "line": 2.5, "over_american": 150, "under_american": -190},
    {"book": "dk", "player": "Aaron Judge", "prop_type": "Home Runs", "line": 0.5, "over_american": 210, "under_american": None},
    # 5+ two-sided dk rows so dk earns a measured overround for the one-sided row above
    {"book": "dk", "player": "P1", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
    {"book": "dk", "player": "P2", "prop_type": "Hits", "line": 0.5, "over_american": -145, "under_american": 115},
    {"book": "dk", "player": "P3", "prop_type": "Hits", "line": 0.5, "over_american": -155, "under_american": 125},
    {"book": "dk", "player": "P4", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
    {"book": "dk", "player": "P5", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
]
DFS_PROPS = [
    {"player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "platforms": ["PrizePicks", "Underdog"],
     "odds_by_platform": {"PrizePicks": None, "Underdog": {"over": {"american": -110, "multiplier": 1.0}, "under": {"american": -130, "multiplier": 0.9}}}, "league": "mlb"},
    {"player": "Juan Soto", "prop_type": "Total Bases", "line": 1.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},
    {"player": "Juan Soto", "prop_type": "Total Bases", "line": 3.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},          # line-gap from 1.5/2.5
    {"player": "Aaron Judge", "prop_type": "Home Runs", "line": 0.5, "platforms": ["Underdog"],
     "odds_by_platform": {"Underdog": {"over": {"american": 200, "multiplier": 1.2}, "under": {"american": None, "multiplier": None}}}, "league": "mlb"},
    {"player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 12.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},   # gap 6.0 > max(2.5, .35*12.5) -> translation rejected -> informational row
    {"player": "Nobody Priced", "prop_type": "Hits", "line": 1.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},          # unmatched
]


def _run():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows(DFS_PROPS, market)
    return {"rows": rows, "unmatched": unmatched}


def test_ev_rows_golden_unchanged():
    with open(FIXTURE, encoding="utf-8") as f:
        golden = json.load(f)
    assert json.dumps(_run(), sort_keys=True) == json.dumps(golden, sort_keys=True)


if __name__ == "__main__":   # regeneration entry point
    with open(FIXTURE, "w", encoding="utf-8") as f:
        json.dump(_run(), f, indent=1, sort_keys=True)
    print("regenerated", FIXTURE)
