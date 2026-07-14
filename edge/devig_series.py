"""Series-win-prob -> per-map-win-prob inversion for best-of-N formats. A
sportsbook (or a devigged series-win estimate) prices P(win the SERIES); the
projection layer needs P(win a single MAP) to feed per-map count models. The
series-win polynomials below are the standard best-of-N formulas and assume
maps are iid (each map is an independent Bernoulli(p) trial, no game-to-game
correlation) -- real series have some map-to-map correlation (momentum,
patch/draft adjustments, a team resting a lead), so this inversion carries a
small, documented bias; treat the recovered map_p as a reasonable point
estimate, not exact.

Both P(p) are strictly increasing on p in (0,1) with a unique root, so
`map_win_prob_from_series` inverts them by bisection rather than a
closed-form solve or Newton's method: Bo5's dP/dp -> 0 at the p -> 0/1
extremes makes Newton ill-conditioned there, while bisection only needs
monotonicity and is unconditionally stable. `series_p` is clamped away from
the raw {0, 1} extremes before inverting (a raw 0/1 series_p is themselves
where the ill-conditioning would bite); the clamped extremes correctly
resolve to a map_p near 0/1, not a diverging or undefined one.

`best_of` must be 1, 3, or 5. A `playAll` format (e.g. count=2, both maps
always played regardless of the first map's result) is NOT a best-of -- it
has no series-win polynomial to invert. Callers holding a playAll format must
price the map directly from a per-map moneyline or a match-line passthrough;
this module does not and cannot handle it, and raises ValueError if asked to.
"""
_EPS = 1e-6
_BISECTION_ITERS = 60  # halves the (0,1) interval 60x -> far below fp64 precision


def series_win_prob(map_p, best_of):
    """P(win the series) given P(win a single map) == map_p, for the given
    best_of format (1, 3, or 5), assuming iid maps. Raises ValueError for any
    other best_of (see module docstring re: playAll formats)."""
    if best_of == 1:
        return map_p
    if best_of == 3:
        return map_p ** 2 * (3 - 2 * map_p)
    if best_of == 5:
        return map_p ** 3 * (6 * map_p ** 2 - 15 * map_p + 10)
    raise ValueError(
        f"best_of must be 1, 3, or 5 (got {best_of!r}); a playAll format "
        "(e.g. count=2, both maps always played) is not a best-of and has "
        "no series-win polynomial"
    )


def map_win_prob_from_series(series_p, best_of):
    """Invert `series_win_prob`: given P(win the series) == series_p, recover
    P(win a single map). Bo1 is the identity (no series to invert). Bo3/Bo5
    invert by bisection on the open interval (0,1); `series_p` is clamped to
    [_EPS, 1-_EPS] first so a raw 0 or 1 resolves to a near-0/near-1 map_p
    instead of hitting the ill-conditioned dP/dp -> 0 extreme. Raises
    ValueError for any best_of other than 1, 3, 5 (see module docstring re:
    playAll formats, which this does not handle)."""
    if best_of == 1:
        return series_p
    if best_of not in (3, 5):
        raise ValueError(
            f"best_of must be 1, 3, or 5 (got {best_of!r}); a playAll format "
            "(e.g. count=2, both maps always played) is not a best-of -- "
            "price it from a per-map moneyline or a match-line passthrough "
            "instead"
        )
    target = min(max(series_p, _EPS), 1 - _EPS)
    lo, hi = 0.0, 1.0
    for _ in range(_BISECTION_ITERS):
        mid = (lo + hi) / 2
        if series_win_prob(mid, best_of) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
