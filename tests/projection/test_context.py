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


from edge.projection.context import platoon_factor, expected_pa_for_slot


def test_platoon_factor_shrinks_toward_base_then_ratios():
    # vs-hand 0.30 over 120 PA, base 0.25, pseudo 60:
    # shrunk = (0.30*120 + 0.25*60) / 180 = 0.28333; factor = 0.28333/0.25 = 1.1333
    assert abs(platoon_factor(0.30, 120, 0.25) - 1.1333) < 1e-3


def test_platoon_factor_clamped_and_neutral_on_missing():
    assert platoon_factor(0.60, 5000, 0.20) == 1.25   # clamp ceiling
    assert platoon_factor(0.05, 5000, 0.30) == 0.80   # clamp floor
    assert platoon_factor(None, 120, 0.25) == 1.0
    assert platoon_factor(0.30, 0, 0.25) == 1.0
    assert platoon_factor(0.30, 120, 0.0) == 1.0


def test_expected_pa_for_slot_table_and_default():
    assert expected_pa_for_slot(1) == 4.7
    assert expected_pa_for_slot(9) == 3.7
    assert expected_pa_for_slot(None) == 4.3
    assert expected_pa_for_slot(12) == 4.3
