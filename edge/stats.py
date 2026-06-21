import math


def poisson_cdf(k, mu):
    """P(X <= k) for X ~ Poisson(mu), computed iteratively (no overflow)."""
    if mu < 0:
        raise ValueError("mu must be >= 0")
    k = int(math.floor(k))
    if k < 0:
        return 0.0
    term = math.exp(-mu)   # P(X = 0)
    total = term
    for i in range(1, k + 1):
        term *= mu / i
        total += term
    return min(total, 1.0)


def poisson_prob_over(line, mu):
    """P(X > line) for X ~ Poisson(mu). A .5 line floors to the integer below."""
    threshold = int(math.floor(line))
    return max(0.0, 1.0 - poisson_cdf(threshold, mu))
