"""Feed 2 (Market EV) pure math: devig sportsbook prop prices, average books into a
consensus true probability, and compare against DFS breakevens. No model, no skill —
this feed's thesis is that the market's devigged price beats a DFS line's implied
breakeven often enough to be +EV on its own. The ONE exception: a DFS line no book
prices exactly is priced by translating the two-sided consensus at the book's other
lines through a fitted distribution (edge.lines), flagged line_gap so the dashboard
holds it to a higher bar. Network lives in ev_run_cli."""
import math

from edge.odds import american_to_implied, dfs_breakeven, UD_BASE, PP_BASE
from edge.clv import pick_key
from edge.lines import translate_p_over, dispersion_c
from edge.anchor import exclude_book
from edge.apps import APPS

HIGHLIGHT_EDGE = 0.03        # display threshold (dashboard highlights >= +3.0 pts)
LINE_GAP_HIGHLIGHT = 0.05    # higher bar for model-translated (line_gap) edges
MIN_TWO_SIDED = 5            # two-sided rows a book needs before we trust its overround
DEFAULT_OVERROUND = 1.05     # fallback book overround when the measured sample is thin

# Per-tier display floor (dashboard highlights >= floor). Soft/anchor edges are held
# to a higher bar than sharp devig. Task 6 and the dashboard rely on these names.
TIER_HIGHLIGHT = {"sharp": HIGHLIGHT_EDGE, "anchor_app": 0.04, "soft": 0.05}


def devig_pair(over_american, under_american):
    """Two-sided American prices -> vig-free P(over), multiplicative method.
    One-sided markets return None — you can't strip vig from half a market."""
    if over_american is None or under_american is None:
        return None
    io = american_to_implied(over_american)
    iu = american_to_implied(under_american)
    total = io + iu
    return (io / total) if total else None


def _book_overrounds(book_rows):
    """Per-book empirical overround = mean(implied_over + implied_under) over that
    book's TWO-SIDED rows this batch, trusted only at >= MIN_TWO_SIDED such rows
    (else DEFAULT_OVERROUND). Measuring a book's own vig beats assuming a flat number."""
    totals = {}
    for r in book_rows:
        oa, ua = r.get("over_american"), r.get("under_american")
        if oa is None or ua is None:
            continue
        totals.setdefault(r["book"], []).append(
            american_to_implied(oa) + american_to_implied(ua))
    return {book: (sum(t) / len(t) if len(t) >= MIN_TWO_SIDED else DEFAULT_OVERROUND)
            for book, t in totals.items()}


def _devig_one_sided(over_american, under_american, overround):
    """One-sided price -> P(over) by stripping the book's own measured overround
    (multiplicative-share): p_over = implied_over/overround, or 1 - implied_under/
    overround when only the under is priced. Favorite-longshot bias makes the share
    assumption least accurate at the tails, so consensus() only ever falls back to
    this for a line no book prices two-sided."""
    if over_american is not None:
        return american_to_implied(over_american) / overround
    if under_american is not None:
        return 1.0 - american_to_implied(under_american) / overround
    return None


def consensus(book_rows, keep_by_book=False, prob_rows=None):
    """Normalized book offers -> {(pick_key, line): {p_over, books[, one_sided]}}.
    Two-sided rows average their devigged P(over) as before. A (key, line) that NO
    book prices two-sided falls back to averaging one-sided estimates (each book's
    own overround stripped off) and carries one_sided=True for reduced-trust display.
    keep_by_book=True additionally records each contributing book's own devigged
    estimate under 'by_book' — required by the app tiers' self-exclusion
    (edge.anchor.exclude_book), never emitted on the sharp path.
    prob_rows is an optional list of direct-probability contributors
    [{book,player,prop_type,line,p_over}] — pre-devigged sources like Kalshi —
    appended to each (key, line)'s two-sided pool and averaged in like any sharp
    book. prob_rows=None -> byte-identical to the two-argument default path."""
    overrounds = _book_overrounds(book_rows)
    two_sided, one_sided = {}, {}
    for r in book_rows:
        key = (pick_key(r["player"], r["prop_type"]), float(r["line"]))
        p = devig_pair(r.get("over_american"), r.get("under_american"))
        if p is not None:
            two_sided.setdefault(key, []).append((r["book"], p))
            continue
        est = _devig_one_sided(r.get("over_american"), r.get("under_american"),
                               overrounds.get(r["book"], DEFAULT_OVERROUND))
        if est is not None:
            one_sided.setdefault(key, []).append((r["book"], est))
    for pr in (prob_rows or []):
        key = (pick_key(pr["player"], pr["prop_type"]), float(pr["line"]))
        two_sided.setdefault(key, []).append((pr["book"], float(pr["p_over"])))
    out = {}
    for k, v in two_sided.items():
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v)}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    for k, v in one_sided.items():
        if k in out:   # a two-sided price exists for this exact line — trust it, drop the estimate
            continue
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v), "one_sided": True}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    return out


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
        elif name in APPS and APPS[name].get("enabled"):
            cfg = APPS[name]
            if cfg.get("role") == "anchor":
                continue        # anchor-grade apps are never bet targets
            if cfg["kind"] == "sportsbook":
                for side in ("over", "under"):
                    am = ((odds or {}).get(side) or {}).get("american")
                    if am is not None:
                        out.append((platform, side, american_to_implied(am)))
            elif cfg["kind"] == "pickem":
                for side in ("over", "under"):
                    mult = ((odds or {}).get(side) or {}).get("multiplier") or cfg.get("flat_multiplier")
                    if mult:
                        out.append((platform, side, dfs_breakeven(cfg["base_decimal"], mult)))
    return out


def _best_side_row(base, p_over, breakevens, extra):
    """Pick the best (platform, side) edge against a P(over) and merge `extra` fields.
    Round-then-subtract: the displayed edge is derived from the displayed prob and
    breakeven so the three numbers reconcile on screen (not the reverse)."""
    best, best_edge = None, None
    for platform, side, be in breakevens:
        cp = p_over if side == "over" else 1.0 - p_over
        edge = cp - be   # full precision for side selection
        if best_edge is None or edge > best_edge:
            best_edge = edge
            cp_r, be_r = round(cp, 4), round(be, 4)
            best = {**base, "side": side, "dfs_platform": platform,
                    "dfs_breakeven": be_r, "consensus_p": cp_r,
                    "market_edge": round(cp_r - be_r, 4), **extra}
    return best


def _index_market(market):
    by_key = {}
    for (key, line), entry in market.items():
        by_key.setdefault(key, {})[line] = entry
    return by_key


def ev_rows(dfs_props, market, app_markets=None):
    """DFS props x tiered markets -> (rows, unmatched_count). The sharp market is
    always consulted first, exactly as before (byte-identical with app_markets=None,
    guarded by tests/test_ev_regression.py). App tiers — ordered [(tier, market)],
    'anchor_app' before 'soft' — are consulted ONLY when the sharp path produced no
    actionable row for the prop's key. anchor_app gets the full exact + line-gap
    treatment; soft is exact-line only, priced per candidate platform with that
    platform's own contribution excluded (edge.anchor.exclude_book). App-tier rows
    carry anchor_tier for the dashboard's TIER_HIGHLIGHT floors."""
    by_key = _index_market(market)
    tier_idx = [(t, _index_market(m)) for t, m in (app_markets or [])]
    rows, unmatched = [], 0
    for p in dfs_props:
        key = pick_key(p["player"], p["prop_type"])
        lines = by_key.get(key)
        base = {"player": p["player"], "prop_type": p["prop_type"], "line": p["line"]}
        if p.get("league"):
            base["league"] = p["league"]
        emitted = False
        if lines:
            exact = lines.get(float(p["line"]))
            if exact is not None:
                extra = {"books": exact["books"], "line_match": True, "book_line": p["line"]}
                if exact.get("one_sided"):
                    extra["one_sided"] = True
                best = _best_side_row(base, exact["p_over"], _breakevens(p), extra)
                if best:
                    rows.append(best)
                emitted = True   # sharp exact consumed the prop (row or silent no-breakeven drop)
            else:
                gap = _line_gap_row(base, p, lines)
                if gap:
                    rows.append(gap)
                    emitted = True
        if not emitted:
            app_row = _app_tier_row(base, key, p, tier_idx)
            if app_row:
                rows.append(app_row)
                emitted = True
        if not emitted:
            if lines:
                rows.append({**base, "side": None, "dfs_platform": (p.get("platforms") or [None])[0],
                             "dfs_breakeven": None, "consensus_p": None, "market_edge": None,
                             "books": next(iter(lines.values()))["books"],
                             "line_match": False, "book_line": sorted(lines)[0]})
            else:
                unmatched += 1
    rows.sort(key=lambda r: (r["line_match"], r["market_edge"] or -9), reverse=True)
    return rows, unmatched


def _app_tier_row(base, key, p, tier_idx):
    """First actionable row from the ordered app tiers, or None."""
    for tier, idx in tier_idx:
        lines = idx.get(key)
        if not lines:
            continue
        exact = lines.get(float(p["line"]))
        if tier == "soft":
            if exact is None:
                continue        # soft tier: exact line only (spec: too weak to extrapolate)
            row = _soft_row(base, p, exact)
        elif exact is not None:
            extra = {"books": exact["books"], "line_match": True,
                     "book_line": p["line"], "anchor_tier": tier}
            if exact.get("one_sided"):
                extra["one_sided"] = True
            row = _best_side_row(base, exact["p_over"], _breakevens(p), extra)
        else:
            row = _line_gap_row(base, p, lines)
            if row:
                row["anchor_tier"] = tier
        if row:
            return row
    return None


def _soft_row(base, p, exact):
    """Exact-line soft-consensus row: every candidate (platform, side) is priced
    against the consensus WITHOUT that platform's own contribution."""
    best, best_edge = None, None
    for platform, side, be in _breakevens(p):
        entry = exclude_book(exact, platform)
        if entry is None:
            continue
        cp = entry["p_over"] if side == "over" else 1.0 - entry["p_over"]
        edge = cp - be
        if best_edge is None or edge > best_edge:
            best_edge = edge
            cp_r, be_r = round(cp, 4), round(be, 4)
            best = {**base, "side": side, "dfs_platform": platform,
                    "dfs_breakeven": be_r, "consensus_p": cp_r,
                    "market_edge": round(cp_r - be_r, 4), "books": entry["books"],
                    "line_match": True, "book_line": p["line"], "anchor_tier": "soft"}
    return best


def _line_gap_row(base, p, lines):
    """A DFS line no book prices exactly -> an actionable translated row, or None to
    fall back to the informational row. Only TWO-SIDED consensus points feed the
    translation — a one-sided estimate is too soft to also extrapolate across a gap."""
    points = [(ln, e["p_over"]) for ln, e in lines.items() if not e.get("one_sided")]
    if not points:
        return None
    trans = translate_p_over(points, float(p["line"]), p["prop_type"],
                             league=p.get("league"))
    if trans is None:
        return None
    tp, method = trans
    nearest = min((ln for ln, _ in points), key=lambda ln: abs(ln - float(p["line"])))
    # A '-discrepancy' method = a wide-gap translation beyond the trusted window,
    # already shrunk toward breakeven in edge.lines. Surface it as a distinct, VISIBLE
    # tier carrying the raw line gap (and its size in sigmas) so the dashboard can flag
    # a discrepancy the trust window used to drop entirely. line_gap stays True so the
    # row keeps the higher line-gap highlight bar.
    discrepancy = method.endswith("-discrepancy")
    base_method = method[: -len("-discrepancy")] if discrepancy else method
    extra = {"books": lines[nearest]["books"], "line_match": False, "line_gap": True,
             "translation": base_method, "book_line": nearest}
    if discrepancy:
        gap = abs(float(p["line"]) - nearest)
        sigma = dispersion_c(p["prop_type"], p.get("league")) * math.sqrt(max(nearest, 1.0))
        extra["discrepancy"] = True
        extra["gap"] = round(gap, 2)
        extra["gap_sigma"] = round(gap / sigma, 2) if sigma else None
    return _best_side_row(base, tp, _breakevens(p), extra)


def match_failure(rows, market, dfs_props):
    """True when both sides delivered data but the join produced nothing — the
    signature of key drift (player/stat naming changed at a source), never a
    legitimately quiet slate. Callers should fail loudly, not publish quietly."""
    return bool(market and dfs_props and not rows)


def ev_envelope(rows, unmatched, sources, generated_at):
    """Top-level ev_board.json document. generated_at injected for purity. v2: rows
    may carry league/line_gap/one_sided fields; sources carry per-league detail. v3:
    the envelope additionally carries a line_board (cross-book line-discrepancy view),
    attached by build_board after this call."""
    return {"schema_version": 3, "generated_at": generated_at,
            "sources": sources, "unmatched_count": unmatched, "props": rows}
