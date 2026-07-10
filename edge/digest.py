"""Nightly digest message (pure). The system taps the operator on the shoulder at
5pm ET instead of waiting to be opened — adherence is the real survival risk."""
DISCORD_CAP = 2000
EV_MIN = 0.03


def _fmt_edge(e):
    return f"{e * 100:+.1f}" if e is not None else "—"


def _best_edge(p):
    e = ((p.get("edge") or {}).get("best") or {}).get("edge")
    return e if e is not None else -9


def build_message(board, ev_board, dash_url):
    if not board:
        return f"The Edge — no board published yet today. {dash_url}"
    focus = [p for p in board.get("props", []) if p.get("in_focus")]
    focus.sort(key=_best_edge, reverse=True)
    lines = [f"**The Edge — tonight** · {len(focus)} in focus"]
    for p in focus[:3]:
        lean = (p.get("projection") or {}).get("lean", "?")
        best = ((p.get("edge") or {}).get("best") or {})
        lines.append(f"• {p['player']} {p['prop_type']} {lean} {p['line']} ({_fmt_edge(best.get('edge'))})")
    if ev_board:
        # `or 0` here is safe (unlike the focus sort) because EV_MIN > 0: a real
        # 0.0 market_edge still fails the >= EV_MIN check either way.
        hot = [r for r in ev_board.get("props", [])
               if r.get("line_match") and (r.get("market_edge") or 0) >= EV_MIN]
        hot.sort(key=lambda r: r["market_edge"], reverse=True)
        if hot:
            lines.append(f"**Market EV** · {len(hot)} rows ≥ +3.0")
            for r in hot[:3]:
                lines.append(f"• {r['player']} {r['prop_type']} {r['side']} {r['line']} "
                             f"@{r['dfs_platform']} ({_fmt_edge(r['market_edge'])})")
        dead = [k for k, v in (ev_board.get("sources") or {}).items() if not v.get("ok")]
        if dead:
            lines.append(f"sources dark: {', '.join(sorted(dead))}")
    lines.append(dash_url)
    msg = "\n".join(lines)
    return msg[:DISCORD_CAP - 1] + "…" if len(msg) > DISCORD_CAP else msg
