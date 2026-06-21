from edge.grading import determine_result


def test_over_wins_when_actual_above_line():
    assert determine_result("OVER", 6.5, 7) == "Win"


def test_over_loses_when_actual_below_line():
    assert determine_result("OVER", 6.5, 6) == "Loss"


def test_under_wins_when_actual_below_line():
    assert determine_result("UNDER", 6.5, 6) == "Win"


def test_push_when_equal_on_whole_line():
    assert determine_result("OVER", 7, 7) == "Push"


def test_void_on_missing_data():
    assert determine_result("OVER", 6.5, None) == "Void"
