def determine_result(direction, line, actual):
    """Return 'Win' / 'Loss' / 'Push' / 'Void' for a prop outcome."""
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
