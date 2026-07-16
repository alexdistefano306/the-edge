# Void sentinel (spec §6.2 / B1): a distinct object a sport's `fetch_actual`
# may return to settle a pick "Void" -- for a retired/walkover match whose
# outcome was NOT "unequivocally determined" at stoppage. It is DELIBERATELY
# distinct from None: a None actual from `fetch_actual` means "not available
# yet -> stay Pending" (grade_run.grade_pending skips it), whereas VOID means
# "settle Void now". Before this, the loop's None-skip made determine_result's
# Void path unreachable, so a retired tennis pick could only mis-grade Win/Loss
# off a partial count or stick Pending forever (spec §6.2).
VOID = object()


def determine_result(direction, line, actual):
    """Return 'Win' / 'Loss' / 'Push' / 'Void' for a prop outcome.

    `actual` may be the VOID sentinel (a sport's fetch_actual signalling a
    retired/walkover match not 'unequivocally determined' at stoppage) -> 'Void'.
    A None actual or None line -> 'Void' (unchanged)."""
    if actual is VOID:
        return "Void"
    if actual is None or line is None:
        return "Void"
    try:
        actual = float(actual)
        line = float(line)
    except (TypeError, ValueError):
        return "Void"
    if actual == line:
        return "Push"
    d = str(direction).upper()
    if d == "OVER":
        return "Win" if actual > line else "Loss"
    if d == "UNDER":
        return "Win" if actual < line else "Loss"
    return "Void"
