import math

from edge.lines import _count_survival
from edge.projection import count


def test_prob_over_matches_count_survival_poisson_path():
    # c <= 1.0 -> pure Poisson; must delegate exactly, not reimplement.
    line, mu, c = 4.5, 5.0, 1.0
    expected = _count_survival(int(math.floor(line)), mu, c)
    assert count.prob_over(line, mu, c) == expected


def test_prob_over_default_c_is_one():
    assert count.prob_over(4.5, 5.0) == count.prob_over(4.5, 5.0, 1.0)


def test_prob_over_nb_path_differs_from_poisson():
    # c > 1.0 -> Negative Binomial; must actually diverge from the Poisson path
    # (same mu, same line) and must still match _count_survival exactly.
    line, mu, c = 4.5, 5.0, 1.6
    expected = _count_survival(int(math.floor(line)), mu, c)
    assert count.prob_over(line, mu, c) == expected
    assert count.prob_over(line, mu, c) != count.prob_over(line, mu, 1.0)


def test_prob_over_floors_half_integer_line_like_count_survival():
    # A half-integer line has no integer inside (floor(line), line], so
    # prob_over(4.5, ...) must equal prob_over at the floored integer threshold.
    mu, c = 6.2, 1.3
    assert count.prob_over(4.5, mu, c) == _count_survival(4, mu, c)


def test_prob_over_monotonic_in_mu_poisson():
    mus = [1.0, 3.0, 6.0, 10.0]
    probs = [count.prob_over(4.5, m, 1.0) for m in mus]
    assert probs == sorted(probs)
    assert probs[0] < probs[-1]


def test_prob_over_monotonic_in_mu_negative_binomial():
    mus = [1.0, 3.0, 6.0, 10.0]
    probs = [count.prob_over(4.5, m, 1.6) for m in mus]
    assert probs == sorted(probs)
    assert probs[0] < probs[-1]
