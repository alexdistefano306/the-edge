def baseline_lean(season_avg, line):
    """Dumb benchmark: bet OVER iff the season average clears the line."""
    return "OVER" if float(season_avg) > float(line) else "UNDER"
