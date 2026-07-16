"""Seeded Monte-Carlo tennis match simulator + prop-distribution layer -- the
tennis analogue of `edge/projection/combo.py` (seeded stdlib MC) sitting on top
of the pure closed-form engine in `edge/projection/tennis_markov.py`. Pure,
stdlib only, NO network, NO I/O, DETERMINISTIC given a passed seed.

Why a full point-process MC (and not just the closed forms)? Every count prop
(Total Games, Games Won, Aces, Double Faults, Break Points Won, ...) is
downstream of ONE correlated point process, and Total Games is *bimodal* over
the number of sets played (a 2-set cluster and a 3-set cluster with a trough
between) -- a shape no single unimodal count law prices correctly (spec S2/S4).
So `simulate_match` plays the real hierarchy -- points -> games (win-by-2,
deuce) -> sets (to 6, win-by-2, tiebreak to 7 at 6-6) -> match (Bo3/Bo5) -- `n`
times and returns per-replicate arrays; `prob_over` reads each family's
empirical `P(stat > line)` off that single mutually-consistent joint.

The iid-point assumption (carried from `tennis_markov`): points are iid
Bernoulli given each player's serve-point-win probability -- no momentum /
fatigue / big-point clutch. A deliberate, disclosed v1 simplification (spec
S3.2 / S9).

Per-service-point ace/DF decomposition (marginal-preserving, TESTED):
    on a service point the server wins w.p. `p_serve`; GIVEN a win it is an ACE
    w.p. `ace_rate / p_serve`; GIVEN a loss it is a DOUBLE FAULT w.p.
    `df_rate / (1 - p_serve)`.
This yields marginals P(win)=p_serve, P(ace)=ace_rate, P(DF)=df_rate exactly
(an ace is a subset of points won on serve; a DF a subset of points lost on
serve). It requires `ace_rate <= p_serve` and `df_rate <= 1 - p_serve`; a caller
violating either is clamped and the result is flagged (`sim.clamped`). Because
aces/DFs are drawn PER SERVICE POINT, their totals inherit the match-length
(service-point-count) variance the MC produces natively -- so marginally aces
are over-dispersed (the whole point of simulating, vs a fixed-n Binomial).

Closed-form vs Monte-Carlo per family (spec S4):
  * closed-form (exact, off `tennis_markov.set_win_prob` + Bo3/Bo5 polynomials,
    no MC noise): `total_sets`, `sets_won`, and the match-win probability.
  * Monte-Carlo (empirical off the sim): `total_games`, `games_won`, `aces`,
    `double_faults`, `break_points_won`, `service_games_lost`,
    `tiebreaks_won`, and `fantasy_score`.

Replicate count `n=20000` (the `combo.py` precedent -- "~1% MC noise at
p~0.5"); high-line ace/DF tail props (P~0.03-0.05) carry larger *relative* MC
error -> flag those lower-confidence upstream.

Determinism: every draw goes through a local `random.Random(seed)` created
inside `simulate_match`; the global RNG is never touched (this module also runs
in an environment where argless time/entropy calls are unavailable, so the seed
MUST be passed in). Same (inputs, seed, n) -> byte-identical arrays; different
seeds are independent runs.
"""
import random
from collections import defaultdict

from edge.projection.tennis_markov import set_win_prob

_EPS = 1e-9

# Families read off the empirical Monte-Carlo distribution.
_MC_FAMILIES = frozenset({
    "total_games", "games_won", "aces", "double_faults",
    "break_points_won", "service_games_lost", "tiebreaks_won", "fantasy_score",
})
# Families served by the exact closed form (tiny discrete support).
_CLOSED_FAMILIES = frozenset({"total_sets", "sets_won"})

# Defensive iteration caps: a win-by-2 game/tiebreak terminates with
# probability 1 for any p in (0, 1), so these are never reached in practice
# (probability of hitting one is astronomically small even at p=0.5); they
# exist only to GUARANTEE termination -- an iterative loop can't RecursionError
# the way a naive unbounded point-score recursion would (tennis_markov S3.2).
_GAME_POINT_CAP = 300
_TB_POINT_CAP = 600


def _clamp01(p):
    return min(1.0 - _EPS, max(_EPS, p))


def _validate_prob(p, name):
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"{name} must be in [0, 1] (got {p!r})")


def _tb_serves_first(n):
    """Does the tiebreak's FIRST server serve point index `n` (0-based)? The
    standard 1-2-2 rotation: point 1 -> first server, then serve alternates
    every 2 points ('other','other','first','first',...). Mirrors
    `tennis_markov._tb_server`, expressed relative to whoever opens the
    tiebreak (a function of the point count only, not the score)."""
    if n == 0:
        return True
    return ((n - 1) // 2) % 2 == 1


def _play_game(rng, p, ace_ratio, df_ratio):
    """Play one service game (same server every point), win-by-2 at >=4 points.
    Returns (server_won, svpts, server_pts_won, aces, dfs). `ace_ratio` =
    ace_rate/p_serve = P(ace | point won on serve); `df_ratio` =
    df_rate/(1-p_serve) = P(DF | point lost on serve)."""
    sp = rp = svpts = aces = dfs = 0
    while True:
        svpts += 1
        if rng.random() < p:
            sp += 1
            if rng.random() < ace_ratio:
                aces += 1
        else:
            rp += 1
            if rng.random() < df_ratio:
                dfs += 1
        if (sp >= 4 or rp >= 4) and abs(sp - rp) >= 2:
            break
        if svpts >= _GAME_POINT_CAP:  # unreachable safety net (see caps note)
            break
    return sp > rp, svpts, sp, aces, dfs


def _play_tiebreak(rng, pA, pB, ar_A, df_A, ar_B, df_B, first_is_A, target):
    """Play one tiebreak to `target` points (win by 2), serve following the
    1-2-2 rotation from whoever opens it (`first_is_A`). Returns
    (a_won, svA, svwA, acA, dfA, svB, svwB, acB, dfB): per-player service
    points, service points WON, aces, and double faults (tiebreak points are
    service points too, so aces/DFs there count)."""
    i = j = 0  # points won by A, B
    svA = svwA = acA = dfA = 0
    svB = svwB = acB = dfB = 0
    while True:
        server_is_A = first_is_A if _tb_serves_first(i + j) else (not first_is_A)
        if server_is_A:
            svA += 1
            if rng.random() < pA:
                i += 1
                svwA += 1
                if rng.random() < ar_A:
                    acA += 1
            else:
                j += 1
                if rng.random() < df_A:
                    dfA += 1
        else:
            svB += 1
            if rng.random() < pB:
                j += 1
                svwB += 1
                if rng.random() < ar_B:
                    acB += 1
            else:
                i += 1
                if rng.random() < df_B:
                    dfB += 1
        if (i >= target or j >= target) and abs(i - j) >= 2:
            break
        if i + j >= _TB_POINT_CAP:  # unreachable safety net (see caps note)
            break
    return (i > j, svA, svwA, acA, dfA, svB, svwB, acB, dfB)


def _sets_closed_form(s, t, best_of):
    """Exact discrete distributions over the number of sets, from the set-win
    probability `s` (regular set) and `t` (the deciding set -- equal to `s`
    unless that set is a super-tiebreak). Enumerates the tiny best-of tree
    (max 5 sets) rather than re-deriving the polynomials by hand, so it is
    exact and naturally handles the super-tiebreak deciding-set case. Returns
    (total_sets_pmf, sets_won_A_pmf, sets_won_B_pmf, match_win_A)."""
    needed = best_of // 2 + 1
    total_pmf = defaultdict(float)
    won_a_pmf = defaultdict(float)
    won_b_pmf = defaultdict(float)

    def rec(a, b, prob):
        if a == needed or b == needed:
            total_pmf[a + b] += prob
            won_a_pmf[a] += prob
            won_b_pmf[b] += prob
            return
        p = t if (a == needed - 1 and b == needed - 1) else s
        rec(a + 1, b, prob * p)
        rec(a, b + 1, prob * (1.0 - p))

    rec(0, 0, 1.0)
    return dict(total_pmf), dict(won_a_pmf), dict(won_b_pmf), won_a_pmf[needed]


class MatchSim:
    """Per-replicate Monte-Carlo record for one simulated matchup plus the
    exact closed forms for the sets/match families. Every list has length `n`
    and is aligned by replicate index, so any combination (e.g. Total Games =
    `games_A[i] + games_B[i]`) stays mutually consistent -- the single joint
    the whole design rests on (spec S1/S4.1).

    Identities held by construction: `bp_won_A == service_games_lost_B` (a
    break by A is a service game B lost) and `bp_won_B == service_games_lost_A`.
    `clamped` is True iff a degenerate ace/DF rate was clamped to preserve the
    decomposition (see module docstring)."""

    __slots__ = (
        "n", "best_of", "super_tiebreak_final", "clamped",
        "set_win_prob", "match_win_prob",
        "games_A", "games_B", "sets_A", "sets_B",
        "svpts_A", "svpts_B", "svpts_won_A", "svpts_won_B",
        "aces_A", "aces_B", "dfs_A", "dfs_B",
        "bp_won_A", "bp_won_B", "service_games_lost_A", "service_games_lost_B",
        "tiebreaks_won_A", "tiebreaks_won_B",
        "_total_sets_pmf", "_sets_won_A_pmf", "_sets_won_B_pmf",
    )


def simulate_match(pA_serve, pB_serve, best_of, ace_rate_A, df_rate_A,
                   ace_rate_B, df_rate_B, *, seed, n=20000,
                   super_tiebreak_final=False):
    """Simulate the tennis point process `n` times and return a `MatchSim`
    (per-replicate arrays + exact closed forms). See the module docstring for
    the ace/DF decomposition, the iid-point assumption, the closed-form vs MC
    split, and the determinism guarantee.

    pA_serve/pB_serve : each player's serve-point-win probability (in [0, 1];
        clamped off the exact {0, 1} extremes internally).
    best_of : match format, 1 / 3 / 5 (winner needs `best_of // 2 + 1` sets).
    ace_rate_A/df_rate_A/ace_rate_B/df_rate_B : per-SERVICE-POINT ace / double-
        fault rates. Must satisfy ace_rate <= p_serve and df_rate <= 1-p_serve;
        a violation is clamped and `sim.clamped` is set True.
    seed : REQUIRED (keyword-only). Drives a local `random.Random(seed)`; the
        global RNG is never used, so runs are reproducible and seeds independent.
    n : replicate count (default 20000, the combo.py "~1% MC noise" precedent).
    super_tiebreak_final : if True, the deciding set (3rd in Bo3, 5th in Bo5)
        is a FULL set whose 6-6 tiebreak is played to 10 points instead of 7 --
        the slam final-set format (all four majors since 2022), matching
        `tennis_markov.set_win_prob(super_tiebreak=True)`. The deciding set's
        games count exactly like any set (a 7-6 deciding set = 7 games).
        NOTE (audit fix): this flag does NOT replace the deciding set with a
        bare 10-point match-tiebreak -- that is a doubles/mixed convention no
        singles DFS prop needs, and modeling it here understated slam Total
        Games by roughly a full set.

    The games counter applies "TB counts as a game": a 7-6 set credits the
    winner 7 games (the tiebreak is the 13th game) and the loser 6 -- in every
    set, including a super-tiebreak deciding set. So modeled Total Games /
    Games Won match settlement (spec S4.2 / S6.1).
    """
    if best_of not in (1, 3, 5):
        raise ValueError(f"best_of must be 1, 3, or 5 (got {best_of!r})")
    if n < 1:
        raise ValueError(f"n must be >= 1 (got {n!r})")
    _validate_prob(pA_serve, "pA_serve")
    _validate_prob(pB_serve, "pB_serve")

    pA = _clamp01(pA_serve)
    pB = _clamp01(pB_serve)

    # Clamp + flag the ace/DF rates so the decomposition ratios stay in [0, 1].
    clamped = False
    ar_A_eff = max(0.0, ace_rate_A)
    ar_B_eff = max(0.0, ace_rate_B)
    df_A_eff = max(0.0, df_rate_A)
    df_B_eff = max(0.0, df_rate_B)
    if ar_A_eff > pA:
        ar_A_eff = pA
        clamped = True
    if ar_B_eff > pB:
        ar_B_eff = pB
        clamped = True
    if df_A_eff > 1.0 - pA:
        df_A_eff = 1.0 - pA
        clamped = True
    if df_B_eff > 1.0 - pB:
        df_B_eff = 1.0 - pB
        clamped = True
    if ace_rate_A < 0 or ace_rate_B < 0 or df_rate_A < 0 or df_rate_B < 0:
        clamped = True

    # Per-point conditional decomposition ratios (both in [0, 1] post-clamp).
    ace_ratio_A = ar_A_eff / pA
    ace_ratio_B = ar_B_eff / pB
    df_ratio_A = df_A_eff / (1.0 - pA)
    df_ratio_B = df_B_eff / (1.0 - pB)

    needed = best_of // 2 + 1
    rng = random.Random(seed)

    games_A = []
    games_B = []
    sets_A = []
    sets_B = []
    svpts_A = []
    svpts_B = []
    svpts_won_A = []
    svpts_won_B = []
    aces_A = []
    aces_B = []
    dfs_A = []
    dfs_B = []
    service_games_lost_A = []
    service_games_lost_B = []
    tiebreaks_won_A = []
    tiebreaks_won_B = []

    for _ in range(n):
        gA = gB = 0
        setsA = setsB = 0
        svA = svB = 0
        svwA = svwB = 0
        acA = acB = 0
        dfA = dfB = 0
        sglA = sglB = 0  # service games lost by A / B
        tbA = tbB = 0
        server_is_A = rng.random() < 0.5  # coin-flip opener (unbiased)

        while setsA < needed and setsB < needed:
            deciding = setsA == needed - 1 and setsB == needed - 1
            # Slam final-set format (audit fix): a deciding set under
            # super_tiebreak_final is a FULL set whose 6-6 TB is to 10 points
            # (tennis_markov.set_win_prob(super_tiebreak=True) semantics) --
            # never a bare match-tiebreak replacing the set.
            tb_target = 10 if (super_tiebreak_final and deciding) else 7

            # Play a full set to 6 (win by 2), tiebreak at 6-6 (to tb_target).
            sgA = sgB = 0
            while True:
                if sgA == 6 and sgB == 6:
                    (a_won, tsvA, tsvwA, tacA, tdfA,
                     tsvB, tsvwB, tacB, tdfB) = _play_tiebreak(
                        rng, pA, pB, ace_ratio_A, df_ratio_A, ace_ratio_B,
                        df_ratio_B, server_is_A, target=tb_target)
                    svA += tsvA; svwA += tsvwA; acA += tacA; dfA += tdfA
                    svB += tsvB; svwB += tsvwB; acB += tacB; dfB += tdfB
                    if a_won:
                        sgA += 1; tbA += 1  # 7-6
                    else:
                        sgB += 1; tbB += 1
                    server_is_A = not server_is_A  # TB receiver serves next set
                    break

                if server_is_A:
                    won, sv, spw, ac, df = _play_game(
                        rng, pA, ace_ratio_A, df_ratio_A)
                    svA += sv; svwA += spw; acA += ac; dfA += df
                    if won:
                        sgA += 1
                    else:
                        sgB += 1; sglA += 1  # A lost serve -> B broke A
                else:
                    won, sv, spw, ac, df = _play_game(
                        rng, pB, ace_ratio_B, df_ratio_B)
                    svB += sv; svwB += spw; acB += ac; dfB += df
                    if won:
                        sgB += 1
                    else:
                        sgA += 1; sglB += 1  # B lost serve -> A broke B
                server_is_A = not server_is_A

                if sgA >= 6 and sgA - sgB >= 2:
                    break
                if sgB >= 6 and sgB - sgA >= 2:
                    break

            gA += sgA
            gB += sgB
            if sgA > sgB:
                setsA += 1
            else:
                setsB += 1

        games_A.append(gA)
        games_B.append(gB)
        sets_A.append(setsA)
        sets_B.append(setsB)
        svpts_A.append(svA)
        svpts_B.append(svB)
        svpts_won_A.append(svwA)
        svpts_won_B.append(svwB)
        aces_A.append(acA)
        aces_B.append(acB)
        dfs_A.append(dfA)
        dfs_B.append(dfB)
        service_games_lost_A.append(sglA)
        service_games_lost_B.append(sglB)
        tiebreaks_won_A.append(tbA)
        tiebreaks_won_B.append(tbB)

    # Closed-form sets/match (exact, off the pure engine). `t` is the deciding
    # set's win prob: under super_tiebreak_final the deciding set is a full set
    # with a 10-point TB at 6-6 (set_win_prob(super_tiebreak=True) -- the slam
    # format), else the regular set-win prob. This matches the MC loop above
    # AND ctx.implied_match_win's anchor target exactly (audit fix).
    s = set_win_prob(pA, pB)
    t = set_win_prob(pA, pB, super_tiebreak=True) if super_tiebreak_final else s
    total_pmf, won_a_pmf, won_b_pmf, match_win_A = _sets_closed_form(s, t, best_of)

    sim = MatchSim()
    sim.n = n
    sim.best_of = best_of
    sim.super_tiebreak_final = super_tiebreak_final
    sim.clamped = clamped
    sim.set_win_prob = s
    sim.match_win_prob = match_win_A
    sim.games_A = games_A
    sim.games_B = games_B
    sim.sets_A = sets_A
    sim.sets_B = sets_B
    sim.svpts_A = svpts_A
    sim.svpts_B = svpts_B
    sim.svpts_won_A = svpts_won_A
    sim.svpts_won_B = svpts_won_B
    sim.aces_A = aces_A
    sim.aces_B = aces_B
    sim.dfs_A = dfs_A
    sim.dfs_B = dfs_B
    # bp_won_A (breaks A made) == B's service games lost, by definition.
    sim.bp_won_A = service_games_lost_B
    sim.bp_won_B = service_games_lost_A
    sim.service_games_lost_A = service_games_lost_A
    sim.service_games_lost_B = service_games_lost_B
    sim.tiebreaks_won_A = tiebreaks_won_A
    sim.tiebreaks_won_B = tiebreaks_won_B
    sim._total_sets_pmf = total_pmf
    sim._sets_won_A_pmf = won_a_pmf
    sim._sets_won_B_pmf = won_b_pmf
    return sim


def _fantasy_scores(sim, player):
    """PrizePicks fantasy score per replicate for `player`:
        +10 (played) +/- 1 per game won/lost +/- 3 per set won/lost
        +1 per ace  -1 per double fault
    PROVISIONAL formula (spec GATE #4 -- confirm the PP weights first-party
    before settlement-grading Fantasy Score); implemented as a cheap hook off
    the already-simulated per-replicate counts."""
    if player == "A":
        gf, ga = sim.games_A, sim.games_B
        sf, sa = sim.sets_A, sim.sets_B
        af, dfl = sim.aces_A, sim.dfs_A
    else:
        gf, ga = sim.games_B, sim.games_A
        sf, sa = sim.sets_B, sim.sets_A
        af, dfl = sim.aces_B, sim.dfs_B
    return [10 + (gf[i] - ga[i]) + 3 * (sf[i] - sa[i]) + af[i] - dfl[i]
            for i in range(sim.n)]


def _mc_series(sim, family, player):
    """The per-replicate value list for a Monte-Carlo family (and `player`)."""
    if family == "total_games":
        return [a + b for a, b in zip(sim.games_A, sim.games_B)]
    if family == "fantasy_score":
        return _fantasy_scores(sim, player)
    by_player = {
        "games_won": (sim.games_A, sim.games_B),
        "aces": (sim.aces_A, sim.aces_B),
        "double_faults": (sim.dfs_A, sim.dfs_B),
        "break_points_won": (sim.bp_won_A, sim.bp_won_B),
        "service_games_lost": (sim.service_games_lost_A, sim.service_games_lost_B),
        "tiebreaks_won": (sim.tiebreaks_won_A, sim.tiebreaks_won_B),
    }
    arr_a, arr_b = by_player[family]
    return arr_a if player == "A" else arr_b


def prob_over(sim, line, family, player="A"):
    """Empirical / closed-form P(stat > line) for `family` off a `MatchSim`.

    Uses the same push convention as `edge.projection.count.prob_over`: the
    survival is STRICTLY above the line (P(X > line)), so a push on an integer
    line is not counted as over, and a half-integer line floors to the same
    threshold as its integer floor.

    `family` is one of: total_games, games_won, total_sets, sets_won, aces,
    double_faults, break_points_won, service_games_lost, tiebreaks_won,
    fantasy_score. `player` ('A' or 'B') selects the subject for the per-player
    families; it is ignored for the symmetric `total_games` / `total_sets`.
    `total_sets` and `sets_won` are served by the EXACT closed form (spec S4);
    all other families are empirical off the Monte-Carlo replicates.
    """
    if player not in ("A", "B"):
        raise ValueError(f"player must be 'A' or 'B' (got {player!r})")

    if family in _CLOSED_FAMILIES:
        if family == "total_sets":
            pmf = sim._total_sets_pmf
        else:  # sets_won
            pmf = sim._sets_won_A_pmf if player == "A" else sim._sets_won_B_pmf
        return sum(p for v, p in pmf.items() if v > line)

    if family not in _MC_FAMILIES:
        raise ValueError(
            f"unknown family {family!r}; expected one of "
            f"{sorted(_MC_FAMILIES | _CLOSED_FAMILIES)}")

    series = _mc_series(sim, family, player)
    over = sum(1 for v in series if v > line)
    return over / sim.n
