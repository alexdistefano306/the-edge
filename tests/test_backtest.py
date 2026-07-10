from edge.backtest import closing_by_date, grade_row, backtest_report

SNAP_EARLY = {"captured_at": "e", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "lean": "OVER", "prob_over": 0.62},
]}
SNAP_LATE = {"captured_at": "l", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.5, "lean": "UNDER", "prob_over": 0.44},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "lean": "lean", "prob_over": 0.52},
    {"player": "Nobody Ever", "prop_type": "Hits", "line": 1.5, "lean": "OVER", "prob_over": 0.61},
    {"player": "No Prob", "prop_type": "Hits", "line": 1.5, "lean": None, "prob_over": None},
]}
PATHS = [("lines/2026-07-01T20-00-00-000Z.json", SNAP_EARLY),
         ("lines/2026-07-01T23-30-00-000Z.json", SNAP_LATE)]
DAY_STATS = {"2026-07-01": {
    "kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0},
    "riley greene": {"strikeOuts": 1, "hits": 2, "totalBases": 2},
}}


def test_closing_by_date_keeps_last_appearance():
    c = closing_by_date(PATHS)
    row = c["2026-07-01"]["kevin gausman|strikeouts"]
    assert row["line"] == 7.5 and row["lean"] == "UNDER"     # late snapshot wins


def test_grade_row_outcomes():
    c = closing_by_date(PATHS)["2026-07-01"]
    g = grade_row(c["kevin gausman|strikeouts"], DAY_STATS["2026-07-01"])
    assert g["outcome"] == "under"                            # 7 vs 7.5
    tb = grade_row(c["riley greene|total bases"], DAY_STATS["2026-07-01"])
    assert tb["outcome"] == "over"                            # 2 vs 1.5
    assert grade_row(c["nobody ever|hits"], DAY_STATS["2026-07-01"]) is None   # name miss
    assert grade_row(c["no prob|hits"], DAY_STATS["2026-07-01"]) is None       # null prob_over


def test_grade_row_push_on_integer_line():
    row = {"player": "Riley Greene", "prop_type": "Hits", "line": 2.0, "prob_over": 0.55, "lean": "OVER"}
    assert grade_row(row, DAY_STATS["2026-07-01"])["outcome"] == "push"        # 2 vs 2.0


def test_backtest_report_counts_and_calibration():
    rep = backtest_report(closing_by_date(PATHS), DAY_STATS)
    assert rep["sample"] == 4          # rows seen
    assert rep["graded"] == 2          # gausman + greene
    assert rep["name_misses"] == 1 and rep["skipped"] == 1
    # lean accuracy: UNDER lean, outcome under -> correct; neutral "lean" excluded
    assert rep["lean"] == {"n": 1, "correct": 1, "accuracy": 1.0,
                           "over": {"n": 0, "accuracy": 0.0},
                           "under": {"n": 1, "accuracy": 1.0}}
    # calibration: 0.44 falls in the 0.40-0.45 bucket with outcome "under" -> over_rate 0
    b = next(x for x in rep["buckets"] if x["lo"] == 0.40)
    assert b["n"] == 1 and b["over_rate"] == 0.0
    assert rep["dates"] == {"first": "2026-07-01", "last": "2026-07-01", "n": 1}
