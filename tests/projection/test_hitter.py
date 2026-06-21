import math

from edge.projection.hitter import project_hitter_stat, hitter_prob_over


def test_projection_is_rate_times_pa_times_multipliers():
    mu = project_hitter_stat(per_pa_rate=0.23, expected_pa=4.3,
                             park_factor=1.05, platoon_mult=1.10)
    assert math.isclose(mu, 0.23 * 4.3 * 1.05 * 1.10, rel_tol=1e-9)


def test_defaults_are_neutral():
    mu = project_hitter_stat(per_pa_rate=0.23)
    assert math.isclose(mu, 0.23 * 4.3, rel_tol=1e-9)


def test_prob_over_half_hit_line_reasonable():
    # ~0.99 expected hits -> P(>=1) ~ 0.63
    p = hitter_prob_over(line=0.5, per_pa_rate=0.23)
    assert 0.55 < p < 0.70
