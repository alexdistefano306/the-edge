"""Book-agnostic prop sourcing: normalize props from any DFS board into one shape
and merge across books. Per-book adapters (prizepicks.py, underdog.py) produce
lists of these normalized props; merge_boards combines them."""
from collections import defaultdict


def normalize_prop(player, prop_type, line, platform, team=None, opponent=None):
    """One canonical prop shape used everywhere downstream."""
    return {
        "player": player,
        "prop_type": prop_type,
        "line": float(line),
        "platform": platform,
        "team": team,
        "opponent": opponent,
    }


def merge_boards(*boards):
    """Combine props from multiple books into one list.

    Dedups *identical* (player, prop_type, line, platform) entries. The SAME
    player+prop at a different line or on a different book is kept — that's a
    distinct bet (and the cross-book line difference is itself signal)."""
    seen, out = set(), []
    for board in boards:
        for p in board:
            key = (str(p["player"]).lower(), str(p["prop_type"]).lower(),
                   float(p["line"]), str(p["platform"]).lower())
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
    return out


def lines_by_player_stat(props):
    """Group props by (player, prop_type) and list each book's line, so a caller
    can see where books disagree on the same prop."""
    grouped = defaultdict(list)
    for p in props:
        grouped[(p["player"], p["prop_type"])].append(
            {"platform": p["platform"], "line": p["line"]})
    return dict(grouped)
