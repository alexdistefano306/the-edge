"""Monte-Carlo combo/fantasy scorer for multi-stat props (PRA, P+R, P+A, R+A,
PP Fantasy Score, ...) that a single count distribution can't price directly.

v1 assumption (spec Sec 4.1.7), stated explicitly: component stats are drawn
INDEPENDENTLY GIVEN a shared per-replicate minutes draw. Correlation across
components is induced ONLY through that shared minutes value -- there is no
fitted residual correlation between e.g. points and assists at a FIXED minutes
total. This is a documented v1 simplification that may understate combo tail
variance (real usage-driven co-movement is stronger than "independent given
minutes"); revisit once residual correlations are fitted from graded data.

Design: each replicate draws one minutes value from `minutes_dist(rng)`, then
for every stat named in `formula` draws a count conditional on that minutes
draw (mean = per-minute rate (from `components`) * minutes; count law =
Poisson unless `c_by_stat` gives that stat a dispersion c > 1.0, in which case
Negative-Binomial via the SAME (mean, c) family as edge.lines._count_survival /
edge.projection.count -- just a draw instead of a survival probability). The
`formula` linearly combines the drawn counts per replicate; the return value is
the empirical fraction of replicates whose combined score exceeds `line`.

Deterministic given `seed`: every draw goes through a local `random.Random(seed)`
instance created inside this call -- the global `random` module RNG is never
touched, so repeated calls with the same seed reproduce byte-identical output
and different seeds are independent."""
import math
import random


def _draw_poisson(rng, mu):
    """One Poisson(mu) draw via Knuth's product-of-uniforms algorithm (exact,
    no numpy dependency -- matches edge.lines._poisson_survival's family)."""
    if mu <= 0:
        return 0.0
    threshold = math.exp(-mu)
    k = 0
    p = 1.0
    while True:
        p *= rng.random()
        if p <= threshold:
            return float(k)
        k += 1


def _draw_count(rng, mu, c):
    """One count draw with mean `mu` and dispersion `c`: plain Poisson at
    c <= 1.0; Negative-Binomial (variance = c^2 * mu, size r = mu / (c^2 - 1)
    -- the SAME parameterization as edge.lines._nb_survival) at c > 1.0, via a
    Gamma-Poisson mixture (draw a Poisson rate from Gamma(r, mu/r), then draw a
    Poisson count from that rate)."""
    if mu <= 0:
        return 0.0
    if c <= 1.0:
        return _draw_poisson(rng, mu)
    r = mu / (c * c - 1.0)
    lam = rng.gammavariate(r, mu / r)
    return _draw_poisson(rng, lam)


def simulate_over(line, components, formula, minutes_dist, c_by_stat=None,
                   n=20000, seed=0):
    """Empirical P(scored_value > line) for a linear `formula` over component
    count stats, Monte-Carlo simulated `n` times.

    components: dict[str, float] -- stat_name -> per-minute rate (mean count
        per minute of play), e.g. {"points": 0.409, "rebounds": 0.170,
        "assists": 0.101}. A replicate's mean for that stat is
        components[stat] * minutes_dist(rng) for that replicate's minutes draw.

    formula: dict[str, float] -- stat_name -> linear weight defining the
        combo/fantasy score, e.g. PRA = {"points": 1, "rebounds": 1,
        "assists": 1} or PP Fantasy Score = {"points": 1, "rebounds": 1.2,
        "assists": 1.5, "steals": 3, "blocks": 3, "turnovers": -1}. Only keys
        in `formula` are scored; a formula key absent from `components`
        contributes 0 (documented, not an error -- lets a caller reuse one
        `components` dict across several combo formulas).

    minutes_dist: callable(rng) -> float -- draws ONE shared minutes value per
        replicate from the given `random.Random` instance. The caller owns the
        distribution shape (WNBA's E[min] + blowout haircut, a fixed constant
        for a deterministic test, etc.); this module only consumes the draw.

    c_by_stat: optional dict[str, float] -- stat_name -> dispersion c for that
        stat's count law (Poisson at c <= 1.0, Negative-Binomial at c > 1.0,
        same family as edge.lines._count_survival). A stat absent from this
        dict (or `c_by_stat=None`) defaults to Poisson (c = 1.0).

    n: replicate count (default 20000 -- enough for ~1% MC noise at p~0.5).

    seed: required for determinism. A local `random.Random(seed)` drives every
        draw; the global RNG is never used, so the same seed always reproduces
        the same result and different seeds are independent runs.
    """
    c_by_stat = c_by_stat or {}
    rng = random.Random(seed)
    over = 0
    for _ in range(n):
        minutes = minutes_dist(rng)
        total = 0.0
        for stat, weight in formula.items():
            rate = components.get(stat)
            if rate is None or weight == 0:
                continue
            mu = rate * minutes
            c = c_by_stat.get(stat, 1.0)
            total += weight * _draw_count(rng, mu, c)
        if total > line:
            over += 1
    return over / n
