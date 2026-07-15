"""Per-league projector registry — the seam that lets `edge/live.py` (MLB-only
today) grow into a multi-sport dispatcher without touching MLB behavior.

A `Projector` bundles everything a league needs to turn a sourced prop +
fetched stats into a numeric projection:
  classify(prop_type)   -> role str (e.g. "pitcher"/"hitter"), used to pick
                            which game log / projector branch applies
  project(prop, stats)  -> {mu, prob_over, variance_class} | None (None means
                            gradeable but not yet numerically projectable)
  projectable           -> frozenset[str] of prop_types this sport can
                            numerically project
  stat_key              -> dict[prop_type, gamelog_stat_key]

`PROJECTORS['mlb']` wraps today's MLB logic (formerly `edge.live.classify_prop`
/`project_prop` + `edge.board.PROP_STAT_KEY`) with no behavior change.
`get_projector('wnba')` returns None until a WNBA projector is registered.
"""
from collections import namedtuple

from edge.intake import variance_class
from edge.projection.pitcher import project_pitcher_ks, pitcher_prob_over
from edge.projection.hitter import project_hitter_stat, hitter_prob_over
from edge.projection.wnba import (
    classify as _wnba_classify, project as _wnba_project,
    PROJECTABLE as WNBA_PROJECTABLE, STAT_KEY as WNBA_STAT_KEY)
from edge.projection.lol import (
    classify as _lol_classify, project as _lol_project,
    PROJECTABLE as LOL_PROJECTABLE, STAT_KEY as LOL_STAT_KEY)
from edge.projection.cs2 import (
    classify as _cs2_classify, project as _cs2_project,
    PROJECTABLE as CS2_PROJECTABLE, STAT_KEY as CS2_STAT_KEY)

Projector = namedtuple("Projector", ["classify", "project", "projectable", "stat_key"])

# prop_type -> the per-game gamelog stat key it maps to (moved from edge.board)
MLB_STAT_KEY = {"Strikeouts": "strikeOuts", "Hits": "hits", "Total Bases": "totalBases"}

MLB_PROJECTABLE = frozenset(MLB_STAT_KEY)

MLB_PITCHER_PROPS = {
    "Strikeouts", "Pitching Outs", "Outs",
    "Walks Allowed", "Earned Runs Allowed", "Hits Allowed", "Pitches Thrown",
}


def _mlb_classify(prop_type):
    """'pitcher' or 'hitter' — drives which game log and projector to use."""
    return "pitcher" if prop_type in MLB_PITCHER_PROPS else "hitter"


def _mlb_project(prop, stats):
    """Pure projection from pre-fetched `stats`. Returns {mu, prob_over,
    variance_class}, or None for a prop type we can't yet project numerically.

    Pitcher 'Strikeouts' stats: {'k_pct', 'expected_ip', 'opp_obp'?}
    Hitter stats: {'per_pa_rate', 'expected_pa'?, 'park_factor'?, 'platoon_mult'?}
    """
    role = _mlb_classify(prop["prop_type"])
    line = prop["line"]
    vc = variance_class(prop["prop_type"])

    if role == "pitcher" and prop["prop_type"] == "Strikeouts":
        opp_obp = stats.get("opp_obp", 0.320)
        okf = stats.get("opp_k_factor", 1.0)
        mu = project_pitcher_ks(stats["k_pct"], stats["expected_ip"], opp_obp, okf)
        return {"mu": mu,
                "prob_over": pitcher_prob_over(line, stats["k_pct"], stats["expected_ip"], opp_obp, okf),
                "variance_class": vc}

    if role == "hitter":
        pa = stats.get("expected_pa", 4.3)
        park = stats.get("park_factor", 1.0)
        platoon = stats.get("platoon_mult", 1.0)
        opf = stats.get("opp_pitcher_factor", 1.0)
        mu = project_hitter_stat(stats["per_pa_rate"], pa, park, platoon, opf)
        return {"mu": mu,
                "prob_over": hitter_prob_over(line, stats["per_pa_rate"], pa, park, platoon, opf),
                "variance_class": vc}

    # e.g. Pitching Outs / Walks Allowed: gradeable, but no numeric projector yet.
    return None


PROJECTORS = {
    "mlb": Projector(classify=_mlb_classify, project=_mlb_project,
                      projectable=MLB_PROJECTABLE, stat_key=MLB_STAT_KEY),
    "wnba": Projector(classify=_wnba_classify, project=_wnba_project,
                       projectable=WNBA_PROJECTABLE, stat_key=WNBA_STAT_KEY),
    "lol": Projector(classify=_lol_classify, project=_lol_project,
                      projectable=LOL_PROJECTABLE, stat_key=LOL_STAT_KEY),
    "cs2": Projector(classify=_cs2_classify, project=_cs2_project,
                      projectable=CS2_PROJECTABLE, stat_key=CS2_STAT_KEY),
}


def get_projector(league):
    """The Projector for `league`, or None if that league has no numeric
    projector registered yet (e.g. 'tennis' -- enabled for Feed 2 but with no
    Feed-1 projector, which is exactly the scan loop's per-league gate)."""
    return PROJECTORS.get(str(league).strip().lower())
