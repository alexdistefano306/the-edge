from edge.projection.baseline import baseline_lean


def test_over_when_avg_above_line():
    assert baseline_lean(season_avg=7.2, line=6.5) == "OVER"


def test_under_when_avg_below_line():
    assert baseline_lean(season_avg=5.9, line=6.5) == "UNDER"


def test_under_on_exact_tie():
    # tie defaults to UNDER (avg does not clear the line)
    assert baseline_lean(season_avg=6.5, line=6.5) == "UNDER"
