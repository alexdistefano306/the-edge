"""Tests for the seeded Monte-Carlo tennis match simulator + prop-distribution
layer (`edge/projection/tennis_sim.py`). Pure, stdlib, deterministic (fixed
seed). Verifies: the ace/DF per-service-point decomposition preserves the
marginals; determinism; ATP-typical means; the required bimodality of Total
Games for a competitive Bo3 (spec S4); the "tiebreak counts as a game" rule;
prob_over monotonicity; closed-form sets matching the MC; and the super-tiebreak
final-set format. No network, no I/O."""
import pytest

from edge.projection import tennis_sim
from edge.projection.tennis_markov import set_win_prob


# ATP-typical serve inputs reused across several tests.
_ATP = dict(
    pA_serve=0.64, pB_serve=0.64, best_of=3,
    ace_rate_A=0.08, df_rate_A=0.03, ace_rate_B=0.08, df_rate_B=0.03,
)


# ---------------------------------------------------------------------------
# Marginals preserved by the ace/DF decomposition
# ---------------------------------------------------------------------------


def test_marginals_serve_win_ace_df_preserved():
    # Over the full match the per-service-point decomposition must reproduce
    # the input marginals: P(server wins point) = p_serve, P(ace) = ace_rate,
    # P(DF) = df_rate. Aggregated over ~1M+ service points, so the empirical
    # rates are far tighter than the ~1% MC-noise band we assert.
    sim = tennis_sim.simulate_match(**_ATP, seed=12345, n=20000)

    svpts_A = sum(sim.svpts_A)
    assert svpts_A > 0
    serve_win_rate = sum(sim.svpts_won_A) / svpts_A
    ace_rate = sum(sim.aces_A) / svpts_A
    df_rate = sum(sim.dfs_A) / svpts_A

    assert serve_win_rate == pytest.approx(0.64, abs=0.01)
    assert ace_rate == pytest.approx(0.08, abs=0.01)
    assert df_rate == pytest.approx(0.03, abs=0.008)

    # B side too (asymmetric inputs to make sure A/B are not swapped).
    sim2 = tennis_sim.simulate_match(
        pA_serve=0.64, pB_serve=0.58, best_of=3,
        ace_rate_A=0.09, df_rate_A=0.02, ace_rate_B=0.04, df_rate_B=0.06,
        seed=777, n=20000,
    )
    assert sum(sim2.svpts_won_B) / sum(sim2.svpts_B) == pytest.approx(0.58, abs=0.01)
    assert sum(sim2.aces_B) / sum(sim2.svpts_B) == pytest.approx(0.04, abs=0.008)
    assert sum(sim2.dfs_B) / sum(sim2.svpts_B) == pytest.approx(0.06, abs=0.008)
    # ...and A's higher ace rate shows up as more A aces per point than B.
    assert sum(sim2.aces_A) / sum(sim2.svpts_A) == pytest.approx(0.09, abs=0.008)


def test_ace_df_bounded_by_service_points_per_replicate():
    sim = tennis_sim.simulate_match(**_ATP, seed=5, n=2000)
    for i in range(sim.n):
        assert 0 <= sim.aces_A[i] <= sim.svpts_A[i]
        assert 0 <= sim.dfs_A[i] <= sim.svpts_A[i]
        assert 0 <= sim.svpts_won_A[i] <= sim.svpts_A[i]


# ---------------------------------------------------------------------------
# Determinism
# ---------------------------------------------------------------------------


def test_determinism_same_seed_identical_arrays():
    a = tennis_sim.simulate_match(**_ATP, seed=7, n=3000)
    b = tennis_sim.simulate_match(**_ATP, seed=7, n=3000)
    for field in ("games_A", "games_B", "sets_A", "sets_B", "svpts_A",
                  "aces_A", "dfs_B", "bp_won_A", "tiebreaks_won_A"):
        assert getattr(a, field) == getattr(b, field)


def test_determinism_different_seed_differs():
    a = tennis_sim.simulate_match(**_ATP, seed=7, n=3000)
    c = tennis_sim.simulate_match(**_ATP, seed=8, n=3000)
    assert a.games_A != c.games_A


# ---------------------------------------------------------------------------
# Mean sanity
# ---------------------------------------------------------------------------


def test_mean_total_games_and_even_split():
    sim = tennis_sim.simulate_match(**_ATP, seed=1, n=20000)
    totals = [ga + gb for ga, gb in zip(sim.games_A, sim.games_B)]
    mean_total = sum(totals) / sim.n
    # A perfectly-equal 0.64/0.64 Bo3 goes ~2.5 long sets (P(3 sets)~=0.5,
    # ~10.3 games/set at 81% holds) -> measured mean ~25.7. Wider than a
    # typical *all-matches* ATP average (many matches are lopsided and short);
    # the band just rejects gross miscounts.
    assert 22.0 <= mean_total <= 28.0

    # Perfectly symmetric matchup -> A wins ~half the matches (best_of=3 ->
    # the winner takes 2 sets).
    a_match_wins = sum(1 for s in sim.sets_A if s == 2) / sim.n
    assert 0.47 <= a_match_wins <= 0.53


def test_mean_aces_equals_rate_times_mean_svpts():
    sim = tennis_sim.simulate_match(**_ATP, seed=2, n=20000)
    mean_aces = sum(sim.aces_A) / sim.n
    mean_svpts = sum(sim.svpts_A) / sim.n
    # Each service point is marginally an ace w.p. ace_rate, so the mean ace
    # count equals ace_rate * mean service points in expectation.
    assert mean_aces == pytest.approx(0.08 * mean_svpts, abs=0.4)


# ---------------------------------------------------------------------------
# Bimodality of Total Games (REQUIRED, spec S4)
# ---------------------------------------------------------------------------


def test_total_games_is_bimodal_for_competitive_bo3():
    from collections import Counter

    sim = tennis_sim.simulate_match(**_ATP, seed=3, n=20000)
    totals = [ga + gb for ga, gb in zip(sim.games_A, sim.games_B)]

    # The two clusters are the 2-set and 3-set matches; locate each cluster's
    # modal Total-Games value from the set count, then require a genuine dip
    # in the histogram BETWEEN those two modes (a trough, i.e. two modes).
    two_set = Counter(t for t, ns in zip(totals, (sa + sb for sa, sb in
                      zip(sim.sets_A, sim.sets_B))) if ns == 2)
    three_set = Counter(t for t, ns in zip(totals, (sa + sb for sa, sb in
                        zip(sim.sets_A, sim.sets_B))) if ns == 3)
    hist = Counter(totals)

    mode_2 = max(two_set, key=two_set.get)
    mode_3 = max(three_set, key=three_set.get)
    assert mode_2 + 2 < mode_3  # the two peaks are clearly separated

    peak_2 = hist[mode_2]
    peak_3 = hist[mode_3]
    trough = min(hist[v] for v in range(mode_2 + 1, mode_3))
    # A real trough: the valley between the peaks sits well below both peaks.
    assert trough < 0.7 * min(peak_2, peak_3)


# ---------------------------------------------------------------------------
# TB-counts-as-a-game (spec S4.2)
# ---------------------------------------------------------------------------


def test_tiebreak_counts_as_a_game():
    # A single set (best_of=1) with high holds reaches 6-6 often. Whenever a
    # tiebreak is played the set is 7-6: the winner is credited 7 games (the
    # TB is the 13th game), the loser 6, Total Games = 13.
    sim = tennis_sim.simulate_match(
        pA_serve=0.85, pB_serve=0.85, best_of=1,
        ace_rate_A=0.10, df_rate_A=0.03, ace_rate_B=0.10, df_rate_B=0.03,
        seed=99, n=5000,
    )
    tb_seen = 0
    for i in range(sim.n):
        ga, gb = sim.games_A[i], sim.games_B[i]
        total = ga + gb
        tbs = sim.tiebreaks_won_A[i] + sim.tiebreaks_won_B[i]
        if tbs == 1:
            tb_seen += 1
            assert total == 13
            assert max(ga, gb) == 7
            assert min(ga, gb) == 6
        else:
            assert tbs == 0
            assert total <= 12  # 6-0 .. 6-4 or 7-5, no 13th game
    assert tb_seen > 0  # the high-hold matchup actually produced tiebreaks


def test_break_points_won_equals_opponent_service_games_lost():
    # bp_won_A (breaks A made) is B's service games A broke == B's service
    # games lost; both are read off the same simulated set, so they match
    # element-for-element.
    sim = tennis_sim.simulate_match(**_ATP, seed=4, n=3000)
    assert sim.bp_won_A == sim.service_games_lost_B
    assert sim.bp_won_B == sim.service_games_lost_A


# ---------------------------------------------------------------------------
# prob_over: monotonicity + push convention + closed-form vs MC
# ---------------------------------------------------------------------------


def test_prob_over_monotone_decreasing_in_line_all_families():
    sim = tennis_sim.simulate_match(**_ATP, seed=6, n=20000)
    lines_by_family = {
        "total_games": [15.5, 20.5, 25.5, 30.5, 35.5],
        "games_won": [7.5, 10.5, 12.5, 15.5],
        "total_sets": [2.5],  # trivially monotone (single threshold)
        "sets_won": [0.5, 1.5],
        "aces": [1.5, 4.5, 7.5, 10.5],
        "double_faults": [0.5, 2.5, 4.5],
        "break_points_won": [0.5, 1.5, 3.5],
        "service_games_lost": [0.5, 1.5, 3.5],
        "tiebreaks_won": [0.5, 1.5],
        "fantasy_score": [10.5, 20.5, 30.5],
    }
    for family, lines in lines_by_family.items():
        vals = [tennis_sim.prob_over(sim, ln, family) for ln in lines]
        for lo, hi in zip(vals, vals[1:]):
            assert hi <= lo + 1e-12
        for v in vals:
            assert 0.0 <= v <= 1.0


def test_prob_over_push_convention_strictly_greater():
    # Half-integer and integer lines follow count.prob_over: P(X > line),
    # strictly greater (a push on an integer line is NOT counted as over).
    sim = tennis_sim.simulate_match(**_ATP, seed=8, n=4000)
    totals = [ga + gb for ga, gb in zip(sim.games_A, sim.games_B)]
    line = 22
    manual = sum(1 for t in totals if t > line) / sim.n
    assert tennis_sim.prob_over(sim, line, "total_games") == pytest.approx(manual)
    # a half-integer sits between integers -> same as flooring
    half = sum(1 for t in totals if t > 22.5) / sim.n
    assert tennis_sim.prob_over(sim, 22.5, "total_games") == pytest.approx(half)


def test_total_sets_closed_form_matches_mc():
    sim = tennis_sim.simulate_match(**_ATP, seed=10, n=20000)
    # closed-form P(total_sets > 2.5) == P(match goes 3 sets)
    cf = tennis_sim.prob_over(sim, 2.5, "total_sets")
    total_sets = [sa + sb for sa, sb in zip(sim.sets_A, sim.sets_B)]
    mc = sum(1 for ts in total_sets if ts > 2.5) / sim.n
    assert cf == pytest.approx(mc, abs=0.02)

    # sanity: closed-form set-win prob is 0.5 for a symmetric matchup
    assert sim.set_win_prob == pytest.approx(0.5, abs=1e-6)
    assert sim.match_win_prob == pytest.approx(0.5, abs=1e-6)


def test_sets_won_closed_form_matches_mc():
    sim = tennis_sim.simulate_match(
        pA_serve=0.66, pB_serve=0.60, best_of=3,
        ace_rate_A=0.08, df_rate_A=0.03, ace_rate_B=0.05, df_rate_B=0.04,
        seed=11, n=20000,
    )
    cf = tennis_sim.prob_over(sim, 1.5, "sets_won", player="A")  # A wins 2 sets
    mc = sum(1 for s in sim.sets_A if s > 1.5) / sim.n
    assert cf == pytest.approx(mc, abs=0.02)
    # A is the stronger server -> favored to win the match
    assert sim.match_win_prob > 0.5


# ---------------------------------------------------------------------------
# super_tiebreak_final
# ---------------------------------------------------------------------------


def test_super_tiebreak_final_set_is_a_full_set():
    # AUDIT FIX: super_tiebreak_final models the SLAM final-set format -- the
    # deciding set is a FULL set whose 6-6 tiebreak is to 10 points -- NOT a
    # bare 1-game match-tiebreak (a doubles convention that understated slam
    # Total Games by roughly a full set). best_of=1 makes the single set the
    # deciding set: it must produce full-set game counts (winner >= 6), never
    # a 1-game "set".
    sim = tennis_sim.simulate_match(
        pA_serve=0.64, pB_serve=0.60, best_of=1,
        ace_rate_A=0.08, df_rate_A=0.03, ace_rate_B=0.05, df_rate_B=0.04,
        seed=21, n=3000, super_tiebreak_final=True,
    )
    for i in range(sim.n):
        winner_games = max(sim.games_A[i], sim.games_B[i])
        assert 6 <= winner_games <= 7        # a real set: 6-x or 7-5 / 7-6
        assert sim.games_A[i] + sim.games_B[i] >= 6


def test_super_tiebreak_final_bo3_deciding_set_games_like_a_regular_set():
    # 3-set replicates under the slam flag carry three FULL sets of games --
    # the deciding set is not shortened (the old behavior capped them at
    # 2 sets + 1 game). A three-full-set Bo3 runs ~28-39 games.
    sim = tennis_sim.simulate_match(
        **_ATP, seed=22, n=4000, super_tiebreak_final=True,
    )
    assert len(sim.games_A) == sim.n
    three_set_totals = [ga + gb for ga, gb, sa, sb in zip(
        sim.games_A, sim.games_B, sim.sets_A, sim.sets_B) if sa + sb == 3]
    assert three_set_totals  # some matches went the distance
    assert min(three_set_totals) >= 18   # three real sets, not 2 sets + 1 game
    assert max(three_set_totals) <= 39   # 13 games/set ceiling
    # And the flag must NOT change how a super-TB'd deciding set counts games
    # relative to a regular deciding set in aggregate terms: the means should
    # be close (the only difference is the 6-6 TB target).
    base = tennis_sim.simulate_match(**_ATP, seed=22, n=4000,
                                     super_tiebreak_final=False)
    mean_flag = sum(sim.games_A[i] + sim.games_B[i] for i in range(sim.n)) / sim.n
    mean_base = sum(base.games_A[i] + base.games_B[i] for i in range(base.n)) / base.n
    assert abs(mean_flag - mean_base) < 1.0


def test_super_tiebreak_closed_form_uses_full_set_semantics():
    # The closed-form deciding-set win prob must be set_win_prob(...,
    # super_tiebreak=True) -- a full set with a TB-to-10 -- and the sim's
    # match_win_prob must equal the mixed polynomial built from it.
    from edge.projection.tennis_markov import (match_win_prob_mixed,
                                               set_win_prob)
    sim = tennis_sim.simulate_match(
        pA_serve=0.70, pB_serve=0.60, best_of=3,
        ace_rate_A=0.08, df_rate_A=0.03, ace_rate_B=0.05, df_rate_B=0.04,
        seed=5, n=200, super_tiebreak_final=True,
    )
    s = set_win_prob(0.70, 0.60)
    s_dec = set_win_prob(0.70, 0.60, super_tiebreak=True)
    assert sim.match_win_prob == pytest.approx(
        match_win_prob_mixed(s, s_dec, 3), abs=1e-12)


# ---------------------------------------------------------------------------
# Degenerate-input clamp + flag
# ---------------------------------------------------------------------------


def test_ace_rate_above_serve_win_is_clamped_and_flagged():
    # ace_rate_A > pA_serve is impossible (an ace is a subset of points won on
    # serve); the sim must clamp it and flag, not crash or produce ace > svpts.
    sim = tennis_sim.simulate_match(
        pA_serve=0.55, pB_serve=0.60, best_of=3,
        ace_rate_A=0.90, df_rate_A=0.03, ace_rate_B=0.05, df_rate_B=0.04,
        seed=31, n=2000,
    )
    assert sim.clamped is True
    # ace rate clamped down to (at most) the serve-win prob
    assert sum(sim.aces_A) / sum(sim.svpts_A) <= 0.56


def test_df_rate_above_serve_loss_is_clamped_and_flagged():
    sim = tennis_sim.simulate_match(
        pA_serve=0.70, pB_serve=0.60, best_of=3,
        ace_rate_A=0.05, df_rate_A=0.90, ace_rate_B=0.05, df_rate_B=0.04,
        seed=32, n=2000,
    )
    assert sim.clamped is True
    # df rate clamped to (at most) 1 - serve-win prob = 0.30
    assert sum(sim.dfs_A) / sum(sim.svpts_A) <= 0.31


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


def test_invalid_best_of_raises():
    with pytest.raises(ValueError):
        tennis_sim.simulate_match(**{**_ATP, "best_of": 2}, seed=1, n=10)


def test_invalid_prob_raises():
    with pytest.raises(ValueError):
        tennis_sim.simulate_match(**{**_ATP, "pA_serve": 1.5}, seed=1, n=10)


def test_prob_over_unknown_family_raises():
    sim = tennis_sim.simulate_match(**_ATP, seed=1, n=100)
    with pytest.raises(ValueError):
        tennis_sim.prob_over(sim, 5.5, "not_a_family")


def test_prob_over_invalid_player_raises():
    sim = tennis_sim.simulate_match(**_ATP, seed=1, n=100)
    with pytest.raises(ValueError):
        tennis_sim.prob_over(sim, 5.5, "aces", player="C")
