"""Tests for the pure hierarchical tennis Markov engine
(`edge/projection/tennis_markov.py`): game-hold closed form, tiebreak DP
(alternating 1-2-2 rotation, folded deuce closed form), set DP (serve-order
independence), and match assembly (delegates to `devig_series`). No I/O, no
network -- pure math, deterministic."""
import pytest

from edge.devig_series import series_win_prob
from edge.projection.tennis_markov import (
    game_hold,
    match_win_prob,
    set_win_prob,
    tiebreak_win_prob,
)


# ---------------------------------------------------------------------------
# game_hold
# ---------------------------------------------------------------------------


def test_game_hold_confirmed_sanity_values():
    # Red-team-verified values (spec S3.1).
    assert game_hold(0.64) == pytest.approx(0.8126, abs=1e-3)
    assert game_hold(0.57) == pytest.approx(0.6700, abs=1e-3)
    assert game_hold(0.59) == pytest.approx(0.7145, abs=1e-3)
    assert game_hold(0.5) == pytest.approx(0.5)


def test_game_hold_endpoints():
    assert game_hold(0.0) == pytest.approx(0.0)
    assert game_hold(1.0) == pytest.approx(1.0)


def test_game_hold_strictly_increasing_on_grid():
    ps = [i / 200 for i in range(1, 200)]  # 0.005 .. 0.995
    vals = [game_hold(p) for p in ps]
    assert vals == sorted(vals)
    assert len(set(vals)) == len(vals)  # strictly increasing, no ties


def test_game_hold_symmetric_ish_sanity():
    # hold at p and "hold" at (1-p) computed as 1 - hold(1-p) should bracket
    # p=0.5 symmetrically: G(0.5+d) should exceed 1 - G(0.5-d) is NOT a valid
    # identity in general (deuce term isn't linear), so just check the sane
    # ordering: a better server (p > 0.5) always holds more than half the
    # time, a worse server (p < 0.5) always holds less than half the time.
    for p in (0.55, 0.6, 0.7, 0.8):
        assert game_hold(p) > 0.5
    for p in (0.45, 0.4, 0.3, 0.2):
        assert game_hold(p) < 0.5


def test_game_hold_out_of_range_raises():
    with pytest.raises(ValueError):
        game_hold(-0.01)
    with pytest.raises(ValueError):
        game_hold(1.01)


# ---------------------------------------------------------------------------
# tiebreak_win_prob
# ---------------------------------------------------------------------------


def test_tiebreak_even_matchup_is_half():
    assert tiebreak_win_prob(0.5, 0.5) == pytest.approx(0.5, abs=1e-9)


def test_tiebreak_strong_server_favored_and_increasing():
    base = tiebreak_win_prob(0.6, 0.4)
    assert base > 0.5
    higher = tiebreak_win_prob(0.7, 0.4)
    assert higher > base


def test_tiebreak_monotone_increasing_in_pA():
    pBs = 0.5
    vals = [tiebreak_win_prob(pA, pBs) for pA in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8)]
    assert vals == sorted(vals)
    assert len(set(vals)) == len(vals)


def test_tiebreak_terminates_near_symmetric_deuce_heavy_inputs():
    # This is exactly the regime (pA ~= pB ~= 0.5-ish, i.e. deuce is most
    # likely / most frequently revisited) that would stack-overflow a naive
    # unbounded win-by-2 recursion. Must simply return a sane probability,
    # not raise RecursionError.
    for pA, pB in ((0.5, 0.5), (0.51, 0.49), (0.5, 0.499999), (0.6, 0.6)):
        val = tiebreak_win_prob(pA, pB)
        assert 0.0 <= val <= 1.0


def test_tiebreak_target_10_runs():
    val = tiebreak_win_prob(0.6, 0.55, target=10)
    assert 0.0 <= val <= 1.0
    assert tiebreak_win_prob(0.5, 0.5, target=10) == pytest.approx(0.5, abs=1e-9)


def test_tiebreak_degenerate_extremes_do_not_raise():
    # pA=1, pB=0 -> A wins every point -> A always wins the tiebreak.
    assert tiebreak_win_prob(1.0, 0.0) == pytest.approx(1.0, abs=1e-6)
    assert tiebreak_win_prob(0.0, 1.0) == pytest.approx(0.0, abs=1e-6)
    # both players win no points on serve / all points on serve (degenerate
    # deuce-fold denominators) must not raise ZeroDivisionError.
    assert 0.0 <= tiebreak_win_prob(1.0, 1.0) <= 1.0
    assert 0.0 <= tiebreak_win_prob(0.0, 0.0) <= 1.0


# ---------------------------------------------------------------------------
# set_win_prob
# ---------------------------------------------------------------------------


def test_set_even_matchup_is_half():
    assert set_win_prob(0.5, 0.5) == pytest.approx(0.5, abs=1e-9)


def test_set_atp_typical_symmetric_matchup_is_half():
    # Same serve strength for both players -> set-win must be 0.5 regardless
    # of the absolute level (a symmetric two-player process).
    assert set_win_prob(0.64, 0.64) == pytest.approx(0.5, abs=1e-6)


def test_set_serve_edge_favors_a():
    assert set_win_prob(0.64, 0.60) > 0.5


def test_set_monotone_increasing_in_pA():
    vals = [set_win_prob(pA, 0.62) for pA in (0.55, 0.60, 0.64, 0.68, 0.72)]
    assert vals == sorted(vals)
    assert len(set(vals)) == len(vals)


def test_set_serve_order_independence():
    # Red-teamed result: set-win probability does not depend on which player
    # serves the set's first game.
    for pA, pB in ((0.64, 0.60), (0.57, 0.62), (0.7, 0.55), (0.5, 0.5)):
        s_a_first = set_win_prob(pA, pB, serve_first="A")
        s_b_first = set_win_prob(pA, pB, serve_first="B")
        assert s_a_first == pytest.approx(s_b_first, abs=1e-9)


def test_set_super_tiebreak_flag_runs_and_is_half_when_symmetric():
    val = set_win_prob(0.64, 0.64, super_tiebreak=True)
    assert val == pytest.approx(0.5, abs=1e-6)
    assert set_win_prob(0.7, 0.5, super_tiebreak=True) > 0.5


def test_set_invalid_serve_first_raises():
    with pytest.raises(ValueError):
        set_win_prob(0.6, 0.5, serve_first="C")


# ---------------------------------------------------------------------------
# match_win_prob
# ---------------------------------------------------------------------------


def test_match_half_set_prob_is_half_for_bo3_and_bo5():
    assert match_win_prob(0.5, 3) == pytest.approx(0.5)
    assert match_win_prob(0.5, 5) == pytest.approx(0.5)


def test_match_matches_devig_series_directly():
    for s in (0.3, 0.45, 0.6, 0.75, 0.9):
        for best_of in (1, 3, 5):
            assert match_win_prob(s, best_of) == series_win_prob(s, best_of)


def test_match_bo5_more_favorite_skewed_than_bo3_above_half():
    for s in (0.55, 0.6, 0.7, 0.8):
        assert match_win_prob(s, 5) > match_win_prob(s, 3)


def test_match_invalid_best_of_raises():
    with pytest.raises(ValueError):
        match_win_prob(0.6, 2)


# ---------------------------------------------------------------------------
# [GATE #1 seed] point-level hold reproduces tour-average hold
# ---------------------------------------------------------------------------


def test_gate1_seed_point_level_hold_reproduces_tour_averages():
    # Point-level check only: G(tour-mean serve-point-win) lands in the
    # tour's typical hold band. The full Jensen-corrected gate --
    # mean(G(p_i)) approx mean(hold_i) computed PER-MATCH-then-averaged over
    # real Sackmann-mirror data (NOT G(mean p), which is a biased convexity
    # artifact per spec S3.3) -- is validated later in T4 against real data,
    # not here (this module has no data access).
    atp_hold = game_hold(0.64)
    assert 0.78 <= atp_hold <= 0.84  # ATP tour hold ~80%

    wta_hold_low = game_hold(0.57)
    wta_hold_high = game_hold(0.59)
    assert 0.65 <= wta_hold_low <= 0.73  # WTA tour hold ~68-70%
    assert 0.65 <= wta_hold_high <= 0.73


# ---------------------------------------------------------------------------
# match_win_prob_mixed (audit fix: slam deciding set has its own win prob)
# ---------------------------------------------------------------------------


def test_match_win_prob_mixed_reduces_to_standard_when_equal():
    from edge.projection.tennis_markov import match_win_prob_mixed
    for s in (0.3, 0.5, 0.6, 0.85):
        for bo in (1, 3, 5):
            assert match_win_prob_mixed(s, s, bo) == pytest.approx(
                match_win_prob(s, bo), abs=1e-12)


def test_match_win_prob_mixed_deciding_set_moves_the_needle():
    from edge.projection.tennis_markov import match_win_prob_mixed
    # A better deciding-set prob raises the match win; worse lowers it.
    base = match_win_prob_mixed(0.6, 0.6, 3)
    assert match_win_prob_mixed(0.6, 0.7, 3) > base
    assert match_win_prob_mixed(0.6, 0.5, 3) < base
    # Bo1: the single set IS the deciding set.
    assert match_win_prob_mixed(0.9, 0.42, 1) == pytest.approx(0.42)


def test_match_win_prob_mixed_invalid_best_of_raises():
    from edge.projection.tennis_markov import match_win_prob_mixed
    with pytest.raises(ValueError):
        match_win_prob_mixed(0.6, 0.6, 2)
