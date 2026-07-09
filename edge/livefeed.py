"""Live-alert lifecycle (pure). An alert opens when a live UD line's market edge
clears LIVE_HIGHLIGHT with an exact line match, updates in place while it lasts,
and closes the moment it stops qualifying — expired alerts are archive material,
never display material. Fatter live holds justify the higher bar vs pregame."""

LIVE_HIGHLIGHT = 0.04   # +4.0 pts; pregame's bar is +3.0 (edge/ev.py HIGHLIGHT_EDGE)


def alert_key(row):
    return "|".join([str(row["player"]).lower().strip(), str(row["prop_type"]).lower().strip(),
                     str(row["line"]), str(row["side"])])


def update_alerts(open_alerts, rows, now):
    """(current open alerts keyed by alert_key, this tick's ev rows, timestamp) ->
    (next open alerts, newly opened list, newly closed list)."""
    qualifying = {alert_key(r): r for r in rows
                  if r.get("line_match") and (r.get("market_edge") or 0) >= LIVE_HIGHLIGHT}
    nxt, opened, closed = {}, [], []
    for k, r in qualifying.items():
        if k in open_alerts:
            keep = dict(open_alerts[k])
            keep.update(r)                       # refresh prices/edge
            nxt[k] = keep
        else:
            fresh = dict(r)
            fresh["opened_at"] = now
            nxt[k] = fresh
            opened.append(fresh)
    for k, a in open_alerts.items():
        if k not in qualifying:
            dead = dict(a)
            dead["closed_at"] = now
            closed.append(dead)
    return nxt, opened, closed


_SITCH = {"Top": "Top", "Bottom": "Bot"}


def context_line(row, live_state):
    """One glanceable line of game context for an alert, or None if the player
    isn't in any live boxscore yet."""
    stats = (live_state.get("player_stats") or {}).get(str(row["player"]).lower().strip())
    if not stats:
        return None
    if row["prop_type"] == "Strikeouts":
        bits = [f"Ks {stats.get('strikeOuts', 0)}"]
        if stats.get("numberOfPitches") is not None:
            bits.append(f"{stats['numberOfPitches']} pitches")
    else:
        bits = [f"H {stats.get('hits', 0)}", f"TB {stats.get('totalBases', 0)}"]
    half = _SITCH.get(str(live_state.get("half")), str(live_state.get("half") or ""))
    if live_state.get("inning") is not None:
        bits.append(f"{half} {live_state['inning']}, {live_state.get('outs', 0)} out")
    return " · ".join(bits)
