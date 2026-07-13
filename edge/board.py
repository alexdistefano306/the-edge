"""Board assembly: turn sourced props + per-prop enrichment into the board.json
data structure. Pure — timestamps and source counts are injected by the caller.

`enrich(prop)` (supplied by the scan, stubbed in tests) returns either:
  {projection, inputs, recent_form, splits, context, data_gaps}   # projectable
  {skip_reason: "..."}                                            # not projectable
"""
import re

from edge.prerank import prerank_score, VARIANCE_WEIGHT
from edge.odds import UD_BASE, PP_BASE, dfs_breakeven, compute_edge
from edge.projection.registry import PROJECTORS

# prop_type -> the per-game gamelog stat key it maps to (sourced from the MLB
# entry of the per-league projector registry — see edge.projection.registry)
PROP_STAT_KEY = PROJECTORS["mlb"].stat_key

# Rank with prob_over clamped to 0.5 +/- this. The model's most extreme outputs are
# disproportionately its biggest errors (winner's curse); capping what extremity can buy
# in the ranking keeps them from monopolizing the focus set. Displayed edge stays true.
RANK_PROB_CLAMP = 0.20


def _kebab(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def slug(prop):
    """Stable id for a prop: player-proptype-line-platform."""
    return "-".join((_kebab(prop["player"]), _kebab(prop["prop_type"]),
                     str(prop["line"]), _kebab(prop.get("platform"))))


def _lean(prob_over):
    if prob_over >= 0.55:
        return "OVER"
    if prob_over <= 0.45:
        return "UNDER"
    return "lean"


def _platform_kind(platform):
    name = str(platform or "").lower()
    if "underdog" in name or name == "ud":
        return "ud"
    if "prizepicks" in name or name == "pp":
        return "pp"
    return None


def _side_and_p(prob_over, lean):
    """The side we'd bet and our probability for it (OVER/neutral -> over side)."""
    if lean == "UNDER":
        return "under", 1.0 - prob_over
    return "over", prob_over


def edge_block(prop, prob_over):
    """Per-platform breakeven + edge for the model's leaned side, plus the best.
    PrizePicks is flat (1.0x); Underdog uses the leaned side's payout_multiplier.
    Returns {my_p, side, best: {platform, breakeven, edge}|None, by_platform}."""
    side, my_p = _side_and_p(prob_over, _lean(prob_over))
    platforms = prop.get("platforms") or ([prop["platform"]] if prop.get("platform") else [])
    obp = prop.get("odds_by_platform")
    if obp is None:
        obp = {prop["platform"]: prop.get("odds")} if prop.get("platform") else {}

    by_platform = {}
    for platform in platforms:
        kind = _platform_kind(platform)
        if kind == "pp":
            be = dfs_breakeven(PP_BASE, 1.0)
            source, american, mult = "prizepicks_assumed", None, 1.0
        elif kind == "ud":
            side_odds = (obp.get(platform) or {}).get(side) or {}
            mult = side_odds.get("multiplier")
            if mult is None:
                continue
            be = dfs_breakeven(UD_BASE, mult)
            source, american = "underdog_real", side_odds.get("american")
        else:
            continue
        by_platform[platform] = {"breakeven": round(be, 4),
                                 "edge": round(compute_edge(my_p, be), 4),
                                 "source": source, "american": american, "multiplier": mult}

    best = None
    if by_platform:
        bp = max(by_platform, key=lambda k: by_platform[k]["edge"])
        best = {"platform": bp, **by_platform[bp]}
    return {"my_p": round(my_p, 4), "side": side, "best": best, "by_platform": by_platform}


def build_board_entry(prop, enriched, rank=None, in_focus=False, prerank=None, edge=None):
    """One board.json prop entry. Projectable entries carry the rating + inputs;
    others carry only a skip_reason. Reserves slots for later-phase data."""
    base = {
        "id": slug(prop),
        "league": prop.get("league"),
        "player": prop["player"],
        "player_id": prop.get("player_id"),
        "team": prop.get("team"),
        "opponent": prop.get("opponent"),
        "venue": prop.get("venue"),
        "prop_type": prop["prop_type"],
        "line": prop["line"],
        "book": prop.get("platform"),
    }
    if "projection" not in enriched:
        base.update({
            "projectable": False, "in_focus": False, "rank": None, "prerank_score": None,
            "projection": None, "edge": None, "inputs": None, "recent_form": None, "splits": None,
            "opponent_context": None, "conditions": None, "matchup": None, "line_history": [],
            "data_gaps": [], "skip_reason": enriched.get("skip_reason", "not_projectable"),
        })
        return base
    proj = dict(enriched["projection"])
    proj["lean"] = _lean(proj["prob_over"])
    base.update({
        "projectable": True, "in_focus": in_focus, "rank": rank, "prerank_score": prerank,
        "projection": proj,
        "edge": edge,
        "inputs": enriched["inputs"],
        "recent_form": enriched.get("recent_form"),
        "splits": enriched.get("splits"),
        "opponent_context": enriched.get("opponent_context"),   # None until Phase D
        "conditions": enriched.get("conditions"),               # None until Phase D
        "matchup": enriched.get("matchup"),
        "line_history": enriched.get("line_history", []),       # grows from archive
        "data_gaps": enriched.get("data_gaps", []),
        "skip_reason": None,
    })
    return base


def build_board(props, enrich, top_n=15):
    """Build all board entries. Every prop is kept. Projectable props are ranked by
    best available edge (prerank score breaks ties); the top `top_n` get in_focus.
    Props whose leaned side has no price sort below priced ones, above unprojectable."""
    scored, skipped = [], []
    for prop in props:
        e = enrich(prop)
        if "projection" not in e:
            skipped.append(build_board_entry(prop, e))
            continue
        prob_over = e["projection"]["prob_over"]
        # cal_p (learned calibration) is the ranking brain when present; raw prob_over
        # remains the model's displayed statement. Missing/null cal_p => rank on raw.
        cal_p = e["projection"].get("cal_p")
        rank_p = cal_p if cal_p is not None else prob_over
        eb = edge_block(prop, prob_over)
        prerank = prerank_score(rank_p, e["projection"]["variance_class"])
        clamped = min(max(rank_p, 0.5 - RANK_PROB_CLAMP), 0.5 + RANK_PROB_CLAMP)
        rank_eb = edge_block(prop, clamped)
        rank_edge = rank_eb["best"]["edge"] if rank_eb["best"] else -999.0
        weight = VARIANCE_WEIGHT.get(e["projection"]["variance_class"], 0.85)
        rank_score = rank_edge * weight if rank_edge > -999.0 else -999.0
        scored.append((rank_score, prerank, prop, e, eb))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    ranked = [build_board_entry(prop, e, rank=i, in_focus=(i <= top_n),
                                prerank=round(pr, 4), edge=eb)
              for i, (be, pr, prop, e, eb) in enumerate(scored, start=1)]
    return ranked + skipped


def board_envelope(entries, source_counts, season, generated_at, slate=None):
    """Top-level board.json document. `generated_at` is injected (ISO-8601 string)
    so this stays pure and testable."""
    return {
        "schema_version": 2,
        "generated_at": generated_at,
        "season": season,
        "slate": slate or {},
        "source_counts": source_counts,
        "props": entries,
    }
