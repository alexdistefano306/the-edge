import math

from edge.projection.pitcher import (
    expected_batters_faced,
    project_pitcher_ks,
    pitcher_prob_over,
)


def test_expected_batters_faced_from_innings_and_obp():
    # 6 IP = 18 outs; bf = 18 / (1 - 0.32) = 26.47
    assert math.isclose(expected_batters_faced(6.0, 0.32), 18 / 0.68, rel_tol=1e-6)


def test_project_ks_is_kpct_times_batters_faced():
    mu = project_pitcher_ks(k_pct=0.28, expected_ip=6.0, opp_obp=0.32)
    assert math.isclose(mu, 0.28 * (18 / 0.68), rel_tol=1e-6)


def test_prob_over_returns_probability():
    p = pitcher_prob_over(line=6.5, k_pct=0.28, expected_ip=6.0, opp_obp=0.32)
    assert 0.0 < p < 1.0
