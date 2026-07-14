"""Series-win-prob -> per-map-win-prob inversion (Bo1/Bo3/Bo5). The forward
polynomials (`series_win_prob`) are the textbook best-of-N formulas assuming
iid maps; `map_win_prob_from_series` inverts them by bisection since both are
strictly increasing on (0,1) with a unique root. Round-trip + known-value +
monotonic + extreme-clamp + invalid-best_of coverage."""
import pytest

from edge.devig_series import map_win_prob_from_series, series_win_prob


def test_bo1_is_identity_both_directions():
    for p in (0.0, 0.1, 0.5, 0.9, 1.0):
        assert series_win_prob(p, 1) == p
        assert map_win_prob_from_series(p, 1) == p


def test_known_value_bo3_p_0_6():
    # 0.6^2 * (3 - 2*0.6) = 0.36 * 1.8 = 0.648
    assert series_win_prob(0.6, 3) == pytest.approx(0.648)
    assert map_win_prob_from_series(0.648, 3) == pytest.approx(0.6, abs=1e-6)


def test_half_is_a_fixed_point_bo3_and_bo5():
    assert series_win_prob(0.5, 3) == pytest.approx(0.5)
    assert series_win_prob(0.5, 5) == pytest.approx(0.5)
    assert map_win_prob_from_series(0.5, 3) == pytest.approx(0.5, abs=1e-9)
    assert map_win_prob_from_series(0.5, 5) == pytest.approx(0.5, abs=1e-9)


def test_round_trip_bo3_and_bo5_over_a_grid():
    for best_of in (3, 5):
        for i in range(1, 20):
            p = i / 20  # 0.05 .. 0.95
            series_p = series_win_prob(p, best_of)
            recovered = map_win_prob_from_series(series_p, best_of)
            assert recovered == pytest.approx(p, abs=1e-9)


def test_series_win_prob_monotonic_increasing():
    for best_of in (3, 5):
        ps = [i / 100 for i in range(1, 100)]
        vals = [series_win_prob(p, best_of) for p in ps]
        assert vals == sorted(vals)
        assert len(set(vals)) == len(vals)  # strictly increasing, no ties


def test_map_win_prob_from_series_monotonic_increasing():
    for best_of in (3, 5):
        series_ps = [i / 100 for i in range(1, 100)]
        vals = [map_win_prob_from_series(sp, best_of) for sp in series_ps]
        assert vals == sorted(vals)


def test_extreme_series_p_clamped_not_diverging():
    # series_p at the raw 0/1 extremes must return near-0/near-1 map_p
    # without raising or diverging (Bo5's dP/dp -> 0 at the extremes is the
    # ill-conditioned case this clamp exists for).
    for best_of in (3, 5):
        p_lo = map_win_prob_from_series(0.0, best_of)
        p_hi = map_win_prob_from_series(1.0, best_of)
        assert 0.0 <= p_lo < 0.05
        assert 0.95 < p_hi <= 1.0


def test_invalid_best_of_raises_value_error():
    with pytest.raises(ValueError):
        series_win_prob(0.5, 2)
    with pytest.raises(ValueError):
        map_win_prob_from_series(0.5, 2)
    with pytest.raises(ValueError):
        map_win_prob_from_series(0.5, 4)
