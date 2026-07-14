import math

import pytest

from edge.projection import binom


def test_known_value_prob_over_0_5_binom_10_0_5():
    # floor(0.5) == 0 -> P(X > 0) == P(X >= 1) == 1 - P(X == 0) == 1 - 0.5**10
    # for X ~ Binomial(10, 0.5).
    assert binom.prob_over(0.5, 10, 0.5) == pytest.approx(1 - 0.5 ** 10)


def test_known_value_mid_case_hand_computed():
    # X ~ Binomial(6, 0.4); P(X > 3) == P(X in {4, 5, 6}).
    # pmf(4) = C(6,4)*0.4^4*0.6^2 = 15 * 0.0256 * 0.36    = 0.13824
    # pmf(5) = C(6,5)*0.4^5*0.6^1 =  6 * 0.01024 * 0.6    = 0.036864
    # pmf(6) = C(6,6)*0.4^6*0.6^0 =  1 * 0.004096 * 1     = 0.004096
    # sum                                                  = 0.1792
    assert binom.prob_over(3.5, 6, 0.4) == pytest.approx(0.1792)


def test_under_dispersion_var_less_than_mean():
    # The whole point: var/mean == 1 - p < 1 for any p > 0, by construction --
    # no dispersion fitting needed, unlike the NB path in edge.lines.
    for n, p in [(20, 0.286), (30, 0.1), (50, 0.5), (40, 0.312), (25, 0.9)]:
        mu = binom.mean(n, p)
        v = binom.var(n, p)
        assert v < mu
        assert v == pytest.approx(mu * (1 - p))
        assert v / mu == pytest.approx(1 - p)


def test_n_zero_is_zero_over_any_nonnegative_line():
    for line in (0, 0.5, 5, 100):
        assert binom.prob_over(line, 0, 0.5) == 0.0


def test_line_at_or_above_n_is_zero():
    assert binom.prob_over(10, 10, 0.5) == 0.0
    assert binom.prob_over(15, 10, 0.5) == 0.0
    assert binom.prob_over(10.0, 10, 0.9) == 0.0


def test_negative_line_is_one():
    assert binom.prob_over(-1, 10, 0.5) == 1.0
    assert binom.prob_over(-0.5, 10, 0.5) == 1.0
    # Holds even when n == 0 -- X is always >= 0, which exceeds any negative floor.
    assert binom.prob_over(-1, 0, 0.5) == 1.0


def test_p_zero_is_zero_over_any_nonnegative_line():
    assert binom.prob_over(0, 10, 0.0) == 0.0
    assert binom.prob_over(5, 10, 0.0) == 0.0


def test_p_one_is_one_over_any_line_below_n():
    assert binom.prob_over(5, 10, 1.0) == 1.0
    assert binom.prob_over(9.9, 10, 1.0) == 1.0
    # but line >= n still floors to 0.0, even at p == 1.0 (can't exceed max)
    assert binom.prob_over(10, 10, 1.0) == 0.0


def test_p_clamped_outside_unit_interval():
    assert binom.prob_over(4.5, 10, 1.5) == binom.prob_over(4.5, 10, 1.0)
    assert binom.prob_over(4.5, 10, -0.3) == binom.prob_over(4.5, 10, 0.0)


def test_n_rounds_expected_team_assist_count():
    assert binom.prob_over(4.5, 10.4, 0.5) == binom.prob_over(4.5, 10, 0.5)
    assert binom.prob_over(4.5, 10.6, 0.5) == binom.prob_over(4.5, 11, 0.5)
    # negative n coerces to 0, same as n == 0
    assert binom.prob_over(0, -5, 0.5) == 0.0


def test_monotonic_decreasing_in_line():
    n, p = 20, 0.3
    lines = [i - 0.5 for i in range(0, n + 1)]  # -0.5, 0.5, 1.5, ..., 19.5
    probs = [binom.prob_over(line, n, p) for line in lines]
    assert probs == sorted(probs, reverse=True)
    assert probs[0] > probs[-1]


def test_monotonic_increasing_in_p():
    n, line = 20, 9.5
    ps = [0.1, 0.3, 0.5, 0.7, 0.9]
    probs = [binom.prob_over(line, n, p) for p in ps]
    assert probs == sorted(probs)
    assert probs[0] < probs[-1]


def test_probability_sums_to_one_via_complementary_lines():
    # P(X > k) + P(X <= k) == 1 exactly, checked against an independent pmf
    # sum computed inline (not reusing binom's internals) for a small n.
    n, p = 12, 0.35
    for k in range(-1, n + 1):
        pmf_sum_le_k = sum(
            math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1)
        )
        expected_over = 1.0 - pmf_sum_le_k if k >= 0 else 1.0
        assert binom.prob_over(k + 0.5 if k < n else k, n, p) == pytest.approx(
            expected_over, abs=1e-9
        )
