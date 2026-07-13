from edge.grade_run_cli import extract_value, gradeable_prop_types

BOX = {"teams": {"home": {"players": {"ID1": {"stats": {
    "batting": {"hits": 2, "runs": 1, "rbi": 3, "homeRuns": 1, "totalBases": 4},
    "pitching": {"strikeOuts": 7, "outs": 18, "baseOnBalls": 2},
}}}}}}


def test_pitcher_prop_reads_pitching_group():
    assert extract_value(BOX, 1, "Strikeouts") == 7
    assert extract_value(BOX, 1, "Pitching Outs") == 18


def test_hitter_prop_reads_batting_group():
    assert extract_value(BOX, 1, "Hits") == 2
    assert extract_value(BOX, 1, "Home Runs") == 1


def test_composite_sums_keys():
    assert extract_value(BOX, 1, "Hits+Runs+RBIs") == 2 + 1 + 3


def test_unmapped_prop_returns_none():
    assert extract_value(BOX, 1, "Saves") is None


def test_gradeable_covers_every_intake_prop():
    # No silent dead-zone: every MLB prop type intake accepts must be auto-gradeable.
    # VARIANCE is league-scoped (Task F3); gradeable_prop_types() is MLB-only today.
    from edge.intake import VARIANCE
    gradeable_lower = {p.lower() for p in gradeable_prop_types()}
    assert set(VARIANCE["mlb"]) <= gradeable_lower
