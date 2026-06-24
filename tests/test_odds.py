# tests/test_odds.py
import pytest
from edge.odds import (
    UNDERDOG_STANDARD, PRIZEPICKS_POWER, efficient_base_decimal,
    UD_BASE, PP_BASE, dfs_breakeven, american_to_implied, compute_edge,
)


def test_efficient_base_picks_the_most_efficient_slip():
    # Underdog 2-pick (3.5x) -> 1.8708 ; PrizePicks 5-pick (20x) -> 1.8206
    assert efficient_base_decimal(UNDERDOG_STANDARD) == pytest.approx(1.8708, abs=1e-4)
    assert efficient_base_decimal(PRIZEPICKS_POWER) == pytest.approx(1.8206, abs=1e-4)
    assert UD_BASE == pytest.approx(1.8708, abs=1e-4)
    assert PP_BASE == pytest.approx(1.8206, abs=1e-4)


def test_dfs_breakeven_scales_with_payout_multiplier():
    assert dfs_breakeven(UD_BASE, 1.0) == pytest.approx(0.5345, abs=1e-4)   # -115
    assert dfs_breakeven(PP_BASE, 1.0) == pytest.approx(0.5493, abs=1e-4)   # -122
    assert dfs_breakeven(UD_BASE, 0.73) == pytest.approx(0.7322, abs=1e-4)  # easy pick
    assert dfs_breakeven(UD_BASE, 1.5) == pytest.approx(0.3564, abs=1e-4)   # hard pick


def test_american_to_implied_known_values():
    assert american_to_implied(-157) == pytest.approx(0.6109, abs=1e-4)
    assert american_to_implied(115) == pytest.approx(0.4651, abs=1e-4)
    assert american_to_implied(-122) == pytest.approx(0.5495, abs=1e-4)


def test_compute_edge_is_my_p_minus_breakeven():
    assert compute_edge(0.62, 0.5345) == pytest.approx(0.0855, abs=1e-4)
    assert compute_edge(0.50, 0.5493) == pytest.approx(-0.0493, abs=1e-4)
