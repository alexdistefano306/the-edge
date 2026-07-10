"""Feed 2 (Market EV) pure math: devig sportsbook prop prices, average books into a
consensus true probability, and compare against DFS breakevens. No model, no skill —
this feed's entire thesis is that the market's devigged price beats a DFS line's
implied breakeven often enough to be +EV on its own. Network lives in ev_run_cli."""
from edge.odds import american_to_implied, dfs_breakeven, UD_BASE, PP_BASE
from edge.clv import pick_key

HIGHLIGHT_EDGE = 0.03   # display threshold (dashboard highlights >= +3.0 pts)


def devig_pair(over_american, under_american):
    """Two-sided American prices -> vig-free P(over), multiplicative method.
    One-sided markets return None — you can't strip vig from half a market."""
    if over_american is None or under_american is None:
        return None
    io = american_to_implied(over_american)
    iu = american_to_implied(under_american)
    total = io + iu
    return (io / total) if total else None


def consensus(book_rows):
    """Normalized book offers -> {(pick_key, line): {p_over, books}} averaging the
    devigged P(over) across books that price the SAME line."""
    acc = {}
    for r in book_rows:
        p = devig_pair(r.get("over_american"), r.get("under_american"))
        if p is None:
            continue
        key = (pick_key(r["player"], r["prop_type"]), float(r["line"]))
        acc.setdefault(key, []).append((r["book"], p))
    return {k: {"p_over": sum(p for _, p in v) / len(v),
                "books": sorted(b for b, _ in v)}
            for k, v in acc.items()}


def _breakevens(entry):
    """A deduped DFS prop -> [(platform, side, breakeven)] for every priced side.
    PrizePicks standard is flat both sides; Underdog uses per-side multipliers."""
    out = []
    for platform in entry.get("platforms", []):
        name = str(platform).lower()
        odds = (entry.get("odds_by_platform") or {}).get(platform)
        if "prizepicks" in name:
            be = dfs_breakeven(PP_BASE, 1.0)
            out += [(platform, "over", be), (platform, "under", be)]
        elif "underdog" in name:
            for side in ("over", "under"):
                mult = ((odds or {}).get(side) or {}).get("multiplier")
                if mult:
                    out.append((platform, side, dfs_breakeven(UD_BASE, mult)))
    return out


def ev_rows(dfs_props, market):
    """DFS props (dedupe_props entries) x market consensus -> (rows, unmatched_count).
    Exact line match -> the best (side, platform) edge. Same player+prop at a
    different book line -> informational row (different bet, no edge claimed).
    No market data for the player+prop at all -> counted unmatched, no row."""
    by_key = {}
    for (key, line), entry in market.items():
        by_key.setdefault(key, {})[line] = entry
    rows, unmatched = [], 0
    for p in dfs_props:
        key = pick_key(p["player"], p["prop_type"])
        lines = by_key.get(key)
        if not lines:
            unmatched += 1
            continue
        exact = lines.get(float(p["line"]))
        base = {"player": p["player"], "prop_type": p["prop_type"], "line": p["line"]}
        if exact is None:
            rows.append({**base, "side": None, "dfs_platform": (p.get("platforms") or [None])[0],
                         "dfs_breakeven": None, "consensus_p": None, "market_edge": None,
                         "books": next(iter(lines.values()))["books"],
                         "line_match": False, "book_line": sorted(lines)[0]})
            continue
        best = None
        best_edge = None
        for platform, side, be in _breakevens(p):
            cp = exact["p_over"] if side == "over" else 1.0 - exact["p_over"]
            edge = cp - be   # full precision for side selection
            if best_edge is None or edge > best_edge:
                best_edge = edge
                cp_r, be_r = round(cp, 4), round(be, 4)
                # Derive the displayed edge from the displayed prob/breakeven so the
                # three numbers reconcile on screen (round-then-subtract, not the reverse).
                best = {**base, "side": side, "dfs_platform": platform,
                        "dfs_breakeven": be_r, "consensus_p": cp_r,
                        "market_edge": round(cp_r - be_r, 4), "books": exact["books"],
                        "line_match": True, "book_line": p["line"]}
        if best:
            rows.append(best)
    rows.sort(key=lambda r: (r["line_match"], r["market_edge"] or -9), reverse=True)
    return rows, unmatched


def match_failure(rows, market, dfs_props):
    """True when both sides delivered data but the join produced nothing — the
    signature of key drift (player/stat naming changed at a source), never a
    legitimately quiet slate. Callers should fail loudly, not publish quietly."""
    return bool(market and dfs_props and not rows)


def ev_envelope(rows, unmatched, sources, generated_at):
    """Top-level ev_board.json document. generated_at injected for purity."""
    return {"schema_version": 1, "generated_at": generated_at,
            "sources": sources, "unmatched_count": unmatched, "props": rows}
