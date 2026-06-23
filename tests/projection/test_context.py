import math

from edge.projection.context import opp_k_factor, opp_pitcher_factor, LEAGUE_K_PCT, LEAGUE_BAA
from edge.projection.pitcher import project_pitcher_ks
from edge.projection.hitter import project_hitter_stat


def test_opp_k_factor_neutral_and_directional():
    assert opp_k_factor(LEAGUE_K_PCT) == 1.0   # league-average lineup -> neutral
    assert opp_k_factor(0.26) > 1.0            # high-K lineup -> boost
    assert opp_k_factor(0.18) < 1.0            # contact lineup -> suppress
    assert opp_k_factor(None) == 1.0           # missing -> neutral
    assert opp_k_factor(0) == 1.0


def test_opp_k_factor_clamped():
    assert opp_k_factor(0.40) == 1.25          # absurd-high clamps
    assert opp_k_factor(0.05) == 0.80          # absurd-low clamps


def test_opp_pitcher_factor_directional_and_clamped():
    assert opp_pitcher_factor(LEAGUE_BAA) == 1.0
    assert opp_pitcher_factor(0.300) > 1.0     # hittable starter -> boost
    assert opp_pitcher_factor(0.200) < 1.0     # tough starter -> suppress
    assert opp_pitcher_factor(None) == 1.0
    assert opp_pitcher_factor(0.500) == 1.25   # clamp


def test_pitcher_projection_scales_with_opp_k_factor():
    base = project_pitcher_ks(0.25, 6.0)
    boosted = project_pitcher_ks(0.25, 6.0, opp_k_factor=1.2)
    assert math.isclose(boosted, base * 1.2, rel_tol=1e-9)


def test_hitter_projection_scales_with_opp_pitcher_factor():
    base = project_hitter_stat(0.30, 4.3)
    boosted = project_hitter_stat(0.30, 4.3, opp_pitcher_factor=1.15)
    assert math.isclose(boosted, base * 1.15, rel_tol=1e-9)


from edge.projection.context import shrink


def test_shrink_pulls_small_samples_toward_prior():
    # 17 PA at .714, prior .36, pseudo 30 -> blended, well below the raw rate
    val = shrink(0.7143, 17, 0.36, 30)
    assert math.isclose(val, (0.7143 * 17 + 0.36 * 30) / (17 + 30), rel_tol=1e-9)
    assert 0.45 < val < 0.50          # tempered, not the raw .71


def test_shrink_barely_moves_large_samples():
    assert abs(shrink(0.30, 600, 0.21, 30) - 0.30) < 0.005


def test_shrink_no_sample_returns_prior():
    assert shrink(0.9, 0, 0.36, 30) == 0.36
    assert shrink(0.9, None, 0.36, 30) == 0.36
