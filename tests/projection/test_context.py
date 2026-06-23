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
