from edge.grading import determine_result, VOID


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


# ---- B1 Void sentinel (spec §6.2) ------------------------------------------
# A sport's fetch_actual may return grading.VOID to signal a retired/walkover
# match whose outcome was not "unequivocally determined" at stoppage. It is a
# DISTINCT object from None (None from fetch_actual means "not available yet,
# stay Pending"; VOID means "settle this pick Void now").


def test_void_sentinel_is_distinct_from_none():
    assert VOID is not None


def test_determine_result_emits_void_for_sentinel():
    # The sentinel resolves to "Void" regardless of direction/line -- a retired
    # match under the line is voided (over side not determined).
    assert determine_result("OVER", 22.5, VOID) == "Void"
    assert determine_result("UNDER", 22.5, VOID) == "Void"
    assert determine_result(None, None, VOID) == "Void"
