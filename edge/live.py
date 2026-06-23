"""The projection glue: turn a sourced prop + fetched stats into a projection.

`project_prop` is PURE (takes pre-fetched stats) so it's fully testable. The live
fetch that produces those stats (MLB StatsAPI) is a thin wrapper built on top of
edge.data.mlb once the board shapes are confirmed.
"""
from edge.intake import variance_class
from edge.projection.pitcher import project_pitcher_ks, pitcher_prob_over
from edge.projection.hitter import project_hitter_stat, hitter_prob_over

PITCHER_PROPS = {
    "Strikeouts", "Pitching Outs", "Outs",
    "Walks Allowed", "Earned Runs Allowed", "Hits Allowed", "Pitches Thrown",
}


def classify_prop(prop_type):
    """'pitcher' or 'hitter' — drives which game log and projector to use."""
    return "pitcher" if prop_type in PITCHER_PROPS else "hitter"


def project_prop(prop, stats):
    """Pure projection from pre-fetched `stats`. Returns {mu, prob_over,
    variance_class}, or None for a prop type we can't yet project numerically.

    Pitcher 'Strikeouts' stats: {'k_pct', 'expected_ip', 'opp_obp'?}
    Hitter stats: {'per_pa_rate', 'expected_pa'?, 'park_factor'?, 'platoon_mult'?}
    """
    role = classify_prop(prop["prop_type"])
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
