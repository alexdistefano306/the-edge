"""The projection glue: turn a sourced prop + fetched stats into a projection.

`project_prop` is PURE (takes pre-fetched stats) so it's fully testable. The live
fetch that produces those stats (MLB StatsAPI) is a thin wrapper built on top of
edge.data.mlb once the board shapes are confirmed.

`classify_prop`/`project_prop` are the stable public surface existing callers
(edge.scan et al) already import; they now delegate to the MLB entry of the
per-league projector registry (edge.projection.registry) so other sports can
plug in alongside MLB without this module changing.
"""
from edge.projection.registry import PROJECTORS, MLB_PITCHER_PROPS as PITCHER_PROPS

_mlb = PROJECTORS["mlb"]


def classify_prop(prop_type):
    """'pitcher' or 'hitter' — drives which game log and projector to use."""
    return _mlb.classify(prop_type)


def project_prop(prop, stats):
    """Pure projection from pre-fetched `stats`. Returns {mu, prob_over,
    variance_class}, or None for a prop type we can't yet project numerically.

    Pitcher 'Strikeouts' stats: {'k_pct', 'expected_ip', 'opp_obp'?}
    Hitter stats: {'per_pa_rate', 'expected_pa'?, 'park_factor'?, 'platoon_mult'?}
    """
    return _mlb.project(prop, stats)
