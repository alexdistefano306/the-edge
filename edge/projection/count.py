"""Thin adapter connecting a per-player projector's `mu` to the dispersion-aware
count survival math that already lives in `edge/lines.py`. `_count_survival(k,
mu, c)` implements Poisson (c <= 1.0) / Negative-Binomial (c > 1.0) survival for
Feed 2's line-gap translation; this module is the seam that lets the projection
layer (Feed 1) call the SAME family for `P(count > line)` given a projected
`mu` -- no new math, just floor-and-delegate."""
import math

from edge.lines import _count_survival


def prob_over(line, mu, c=1.0):
    """P(X > line) for a count stat with mean `mu` and dispersion `c` (Poisson
    at c <= 1.0, Negative-Binomial at c > 1.0 -- see edge.lines._count_survival,
    the single source of truth for this family). `line` floors to its integer
    threshold exactly like lines.py's own callers (e.g. edge.calib's mu
    inversion): a half-integer line has no integer inside (floor(line), line],
    so P(X > line) == P(X > floor(line))."""
    return _count_survival(int(math.floor(line)), mu, c)
