"""Exact Binomial survival for UNDER-DISPERSED counts -- the LoL assists path.

An assist is a bounded partition of a team's total assists among its <=5
players: each of the team's assists is "won" by a given player with
probability equal to their (shrunk) assist-share `p`, so
`assists ~ Binomial(n, p)` where `n` is the team's expected assist total for
the map/series. This gives `var = n*p*(1-p) = mu*(1-p)`, i.e.
`var/mean = 1-p < 1` whenever `p > 0` -- under-dispersed BY CONSTRUCTION, with
no dispersion parameter to fit.

Deliberately NOT routed through `edge.projection.count.prob_over` /
`edge.lines._count_survival`: that family dispatches Poisson (c <= 1.0) /
Negative-Binomial (c > 1.0) and FLOORS any c <= 1.0 to pure Poisson (see the
"Singles is sub-Poisson" note in edge/lines.py) -- it structurally cannot
express var/mean < 1, only >= 1. Assists need this exact Binomial pmf
instead; NB (which only widens the tail, c > 1.0) is even further from
right.

`n` is the expected team-assist total (a projected mean, generally
non-integer) -- Binomial trials must be a whole count, so it is coerced via
`round()` to the nearest non-negative int. This is a deliberate v1
approximation (rounding the mean rather than, say, mixing over a
distribution of n); documented here rather than silently done. `p` is the
player's (shrunk) assist-share and is clamped to [0, 1] defensively.
"""
import math


def prob_over(line, n, p):
    """P(X > floor(line)) for X ~ Binomial(n, p) -- matches
    `count.prob_over`'s convention (strictly greater than the floored line;
    a half-integer line has no integer inside (floor(line), line], so
    P(X > line) == P(X > floor(line))).

    Edge cases: `n == 0` -> 0.0 for any line >= 0 (no team assists to win).
    `line >= n` -> 0.0 (can't exceed the max possible value, even at p ==
    1.0). Negative line -> 1.0 (X is always >= 0, which exceeds any negative
    floor, even when n == 0)."""
    n = max(0, round(n))
    p = min(1.0, max(0.0, p))
    k = math.floor(line)
    if k < 0:
        return 1.0
    if n == 0 or k >= n:
        return 0.0
    return _survival(k, n, p)


def _survival(k, n, p):
    """P(X > k) for X ~ Binomial(n, p), 0 <= k < n, via the exact pmf. Sums
    whichever tail has fewer terms -- the upper tail P(X > k) or the lower
    tail P(X <= k) -- for numerical stability; stays exact and cheap for the
    small n LoL sees (~20-60 team assists per map/series)."""
    upper_terms = n - k - 1
    lower_terms = k + 1
    if upper_terms <= lower_terms:
        return sum(_pmf(i, n, p) for i in range(k + 1, n + 1))
    return 1.0 - sum(_pmf(i, n, p) for i in range(0, k + 1))


def _pmf(i, n, p):
    return math.comb(n, i) * (p ** i) * ((1 - p) ** (n - i))


def mean(n, p):
    """E[X] for X ~ Binomial(n, p)."""
    return n * p


def var(n, p):
    """Var(X) for X ~ Binomial(n, p): n*p*(1-p) == mu*(1-p), so
    var/mean == 1-p < 1 whenever p > 0 -- under-dispersed relative to Poisson
    (var/mean == 1) by construction, not by fitting a dispersion parameter
    the way edge.lines.DISPERSION does for the NB/Poisson family."""
    return n * p * (1 - p)
