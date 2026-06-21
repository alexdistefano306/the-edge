import math

from edge.stats import poisson_cdf, poisson_prob_over


def test_cdf_at_zero_equals_exp_neg_mu():
    assert math.isclose(poisson_cdf(0, 2.0), math.exp(-2.0), rel_tol=1e-9)


def test_prob_over_half_line_is_one_minus_cdf_floor():
    # over 6.5 with mu=7 -> P(X >= 7) = 1 - cdf(6)
    expected = 1 - poisson_cdf(6, 7.0)
    assert math.isclose(poisson_prob_over(6.5, 7.0), expected, rel_tol=1e-9)


def test_prob_over_is_between_zero_and_one():
    p = poisson_prob_over(0.5, 0.99)
    assert 0.0 < p < 1.0


def test_higher_mu_gives_higher_prob_over():
    assert poisson_prob_over(6.5, 8.0) > poisson_prob_over(6.5, 6.0)
