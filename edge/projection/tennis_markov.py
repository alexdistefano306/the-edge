"""Pure hierarchical point -> game -> tiebreak -> set -> match Markov engine
for tennis, driven only by each player's serve-point-win probability. No I/O,
no network, stdlib only -- the tennis analogue of `edge/devig_series.py`
(series<->map inversion) and `edge/projection/cs2_rounds.py` / `count.py`
(small pure per-stat math): every function here is a closed form or a small
exact DP over a bounded state space, safe to call from a pure projector with
no external data.

Assumption carried throughout: points within a match are iid Bernoulli given
each player's serve-point-win probability (no momentum / fatigue / big-point
clutch effects) -- a deliberate, disclosed v1 simplification (see the tennis
design spec, `docs/superpowers/specs/2026-07-14-the-edge-tennis-model-design.md`,
S3.2). Set-win probability is proven (by a full alternating-serve DP,
red-teamed separately from this module) to be independent of which player
serves the set's first game -- `set_win_prob`'s `serve_first` kwarg exists
only so callers can verify that invariant, not because it changes the
result.
"""

from edge.devig_series import series_win_prob

_EPS = 1e-9


def _clamp01(p, eps=_EPS):
    """Clamp a probability into [eps, 1-eps] -- avoids exact-0/1 degenerate
    inputs that would divide by zero in the tiebreak deuce closed form (e.g.
    pA=0, pB=0 -> a=b=0 -> 0/0). Realistic serve-point-win probabilities are
    never exactly 0 or 1, so this never perturbs a real input."""
    return min(1.0 - eps, max(eps, p))


def _validate_prob(p, name):
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"{name} must be in [0, 1] (got {p!r})")


def game_hold(p):
    """P(server holds serve) for standard 15/30/40/deuce scoring, given the
    server's per-point win probability `p` (iid points). Closed form:

        G(p) = p^4 + 4 p^4 (1-p) + 10 p^4 (1-p)^2
             + [p^2 / (1 - 2p(1-p))] * 20 p^3 (1-p)^3

    The bracketed deuce factor is P(win the next two points before the
    opponent does | at deuce) = p^2 / (p^2 + (1-p)^2) (win 2 in a row else
    reset back to deuce) -- algebraically identical to the spec's
    `1 - 2p(1-p)` denominator (`1 - 2p(1-p) == p^2 + (1-p)^2`); used here
    since it is never zero for any p in [0, 1] (minimum 0.5 at p=0.5), so no
    clamping is needed for this function. Strictly increasing on (0,1);
    G(0)=0, G(0.5)=0.5, G(1)=1. Confirmed sanity values (red-team-verified):
    G(0.64)=0.8126, G(0.57)=0.6700, G(0.59)=0.7145.
    """
    _validate_prob(p, "p")
    q = 1.0 - p
    deuce_factor = (p * p) / (p * p + q * q)
    return (
        p ** 4
        + 4 * p ** 4 * q
        + 10 * p ** 4 * q ** 2
        + deuce_factor * 20 * p ** 3 * q ** 3
    )


def _tb_server(n):
    """Server of the (n+1)-th tiebreak point, given `n` points already
    played, under the standard 1-2-2 rotation: point 1 is served by 'A',
    then serve alternates every 2 points ('B','B','A','A','B','B',...).
    Purely a function of the point COUNT so far, not of the score -- this is
    what makes the DP below tractable (the server for any reachable state is
    known in closed form; no need to carry it as extra DP state)."""
    if n == 0:
        return "A"
    block = (n - 1) // 2
    return "B" if block % 2 == 0 else "A"


def tiebreak_win_prob(pA, pB, target=7):
    """P(player A wins a tiebreak to `target` points, win by 2), points
    alternating server per the standard 1-2-2 rotation (`_tb_server`). Set
    `target=10` for a slam deciding-set super-tiebreak (since 2022);
    `target=7` is the standard in-set tiebreak.

    Exact DP over the bounded pre-deuce point states (i, j) = points won by
    (A, B); memoized, so each reachable state is evaluated once. A win-by-2
    tiebreak is UNBOUNDED past (target-1)-(target-1) (e.g. 7-7, 8-8, ... at
    target=7) -- naive recursion there stack-overflows (RecursionError).

    Every path that reaches the unbounded region MUST pass through the
    single entry point (target-1, target-1) first: the score changes by one
    point at a time, and every OTHER state at or beyond the (target-1,
    target-1) boundary is already a terminal win/loss (checked below before
    the fold, e.g. at target=7: (7,5) and (5,7) resolve directly; (7,6) and
    (6,7) can only be reached FROM (6,6) or from an already-terminal state,
    so they are never explored). So folding the recursion to a closed form
    exactly at (target-1, target-1) is exact -- not an approximation of
    reachability -- and keeps recursion depth bounded by 2*(target-1).

    The fold uses the standard alternating-serve deuce closed form: treat the
    continuation past (target-1, target-1) as repeated 2-point rounds (one
    point on each player's serve, order within the round doesn't matter for
    which player nets both). A round nets A +2 with probability
    `a = pA*(1-pB)` (A wins the point on A's own serve AND wins the point on
    B's serve); nets B +2 with probability `b = (1-pA)*pB`; a split round
    (1-1) nets 0 and the round repeats. Summing the resulting geometric
    series gives P(A wins from the fold) = a / (a + b).
    """
    _validate_prob(pA, "pA")
    _validate_prob(pB, "pB")
    pA = _clamp01(pA)
    pB = _clamp01(pB)
    memo = {}

    def rec(i, j):
        if i >= target and i - j >= 2:
            return 1.0
        if j >= target and j - i >= 2:
            return 0.0
        if i == target - 1 and j == target - 1:
            a = pA * (1 - pB)
            b = (1 - pA) * pB
            return a / (a + b)  # a+b > 0 always: pA, pB clamped off {0,1}
        key = (i, j)
        if key in memo:
            return memo[key]
        server = _tb_server(i + j)
        if server == "A":
            val = pA * rec(i + 1, j) + (1 - pA) * rec(i, j + 1)
        else:
            val = pB * rec(i, j + 1) + (1 - pB) * rec(i + 1, j)
        memo[key] = val
        return val

    return rec(0, 0)


def _other(player):
    return "B" if player == "A" else "A"


def set_win_prob(pA, pB, serve_first="A", super_tiebreak=False):
    """P(player A wins a set) to 6 games, win by 2, tiebreak at 6-6 (a
    10-point super-tiebreak instead, if `super_tiebreak=True` -- used for a
    deciding-set slam final set since 2022, see `tiebreak_win_prob`).

    Exact DP over game-score states (i, j) = games won by (A, B), i, j in
    [0, 6]; A holds their own service games with probability `game_hold(pA)`
    and breaks B's service games with probability `1 - game_hold(pB)`
    (symmetrically for B). At 6-6, folds into a genuinely separate, bounded
    computation, `tiebreak_win_prob(pA, pB, ...)` -- not a recursive call
    back into this DP.

    `serve_first` ('A' or 'B') exists only so callers can verify a proven
    (red-teamed, full alternating-serve DP) invariant: set-win probability
    does NOT depend on which player serves the set's first game -- both
    values should agree to floating-point precision. It is not needed for
    correct pricing (either convention gives the same, correct answer); the
    only real omission versus a true match is set-to-set momentum, a
    deliberate v1 simplification (this engine treats sets as iid given pA,
    pB), not a serve-order bias.
    """
    if serve_first not in ("A", "B"):
        raise ValueError(f"serve_first must be 'A' or 'B' (got {serve_first!r})")
    hold_a = game_hold(pA)
    hold_b = game_hold(pB)
    tb_target = 10 if super_tiebreak else 7
    memo = {}

    def rec(i, j):
        if i >= 6 and i - j >= 2:
            return 1.0
        if j >= 6 and j - i >= 2:
            return 0.0
        if i == 6 and j == 6:
            return tiebreak_win_prob(pA, pB, tb_target)
        key = (i, j)
        if key in memo:
            return memo[key]
        server = serve_first if (i + j) % 2 == 0 else _other(serve_first)
        if server == "A":
            val = hold_a * rec(i + 1, j) + (1 - hold_a) * rec(i, j + 1)
        else:
            val = hold_b * rec(i, j + 1) + (1 - hold_b) * rec(i + 1, j)
        memo[key] = val
        return val

    return rec(0, 0)


def match_win_prob(s, best_of):
    """P(player A wins the match), given `s` = P(A wins a SET) and the match
    format (`best_of` in {1, 3, 5}). Delegates to
    `edge.devig_series.series_win_prob` (the standard best-of-N polynomials
    treating the series' units as iid Bernoulli(unit_p)) rather than
    re-deriving the polynomials -- sets ARE iid here because `set_win_prob`
    is independent of serve order and (as documented there) carries no
    set-to-set momentum term in this pure engine, so the iid-units
    assumption `devig_series` was written for (originally iid maps) applies
    exactly to iid sets too. `best_of` must be 1, 3, or 5 (raises
    ValueError otherwise, same as `devig_series.series_win_prob`)."""
    return series_win_prob(s, best_of)


def match_win_prob_mixed(s, s_dec, best_of):
    """P(player A wins the match) when the DECIDING set has a different win
    probability `s_dec` than a regular set's `s` -- the slam final-set format
    (deciding set played to 6/win-by-2 like any set, but its 6-6 tiebreak is
    to 10 points, so `s_dec = set_win_prob(pA, pB, super_tiebreak=True)`).
    Reduces exactly to `match_win_prob(s, best_of)` when `s_dec == s`.

    Enumerating by which set A clinches (losses before the clinch are among
    the NON-deciding sets, all iid at `s`; only a full-distance match reaches
    the deciding set):
      Bo1: the single set IS the deciding set -> s_dec.
      Bo3: win-in-2 s^2, win-in-3 2*s*(1-s)*s_dec.
      Bo5: win-in-3 s^3, win-in-4 3*s^3*(1-s), win-in-5 6*s^2*(1-s)^2*s_dec.
    Raises ValueError for any other best_of (same contract as
    `match_win_prob` / `devig_series.series_win_prob`)."""
    if best_of == 1:
        return s_dec
    if best_of == 3:
        return s * s + 2.0 * s * (1.0 - s) * s_dec
    if best_of == 5:
        q = 1.0 - s
        return s ** 3 + 3.0 * s ** 3 * q + 6.0 * s * s * q * q * s_dec
    raise ValueError(
        f"best_of must be 1, 3, or 5 (got {best_of!r}); see match_win_prob"
    )
