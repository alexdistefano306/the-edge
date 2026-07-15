"""Tennis projection model core (T3, spec §5 / §4.1) -- the tennis analogue of
`edge/projection/lol.py`, but structurally novel: a tennis prop is priced off a
TWO-player point-process simulation, and (spec §4.1/M4) that simulation is run
ONCE PER MATCH by the enricher (T5), NOT once per prop. So this module has two
public entry points:

  * `build_match_sim(...)` -- the once-per-match builder the enricher calls. It
    does the whole model pipeline: shrink each player's serve/return/ace/df
    toward the tour prior (Efron-Morris), Barnett-Clarke opponent combine ->
    (pA_serve, pB_serve), ATP surface weighting of the ace rates, and the
    Elo-anchor logit-blend re-centering (spec §5.1) -- then runs
    `tennis_sim.simulate_match` exactly once and returns the sim plus the
    derived inputs and any data_gaps (e.g. not-anchored).

  * `project(prop, stats)` -- the `registry.Projector` entry point. It reads the
    PRE-BUILT sim out of `stats` and does NOT re-simulate (M4: re-simulating per
    prop would both cost O(props) sims and break the "one mutually-consistent
    joint" guarantee -- B's props would draw a different sim than A's). It picks
    the family + subject player + line off the prop, reads `mu` (the family mean)
    and `prob_over` off that single distribution, sets the variance class, and
    folds in the build-time data_gaps. Returns the exact keys
    {mu, prob_over, variance_class, data_gaps} (`scan._blind_projection` + the
    enricher's `pop("data_gaps")` depend on them), or None (fail-soft skip) when
    the prop is not projectable or the sim is absent.

ATP first (v1, spec §9): the games/sets family {Total Games, Games Won, Total
Sets, Sets Won} is fully live; the serve-stat family {Aces, Double Faults, Break
Points Won} is priced + lag-graded (GATE #2). WTA is priced with WTA params only
when the caller passes tour='wta'.

This module is PURE (math only) -- the T5 scan branch fetches the two players'
profiles / surface / format / Elo anchor and hands them in; nothing here touches
the network. The projector is deliberately NOT registered in
`registry.PROJECTORS` here (that is T5, landing it together with the enricher so
tennis never sits registered-but-inert).
"""
from collections import namedtuple

from edge import sources
from edge.projection import tennis_context as ctx
from edge.projection import tennis_sim
from edge.projection.registry import Projector

# Canonical market strings `edge/sources.py` emits for tennis (the MAJOR-4 trap:
# the enricher gate is `prop_type in PROJECTABLE`, so these MUST be the exact
# canonical strings -- a mismatch silently drops the live markets). v1 set:
# games/sets fully live + the serve-stat family priced/lag-graded (spec §9).
_GAMES_SETS = ("Total Games", "Games Won", "Total Sets", "Sets Won")
_SERVE_STATS = ("Aces", "Double Faults", "Break Points Won")

PROJECTABLE = frozenset(_GAMES_SETS + _SERVE_STATS)

# canonical prop string -> tennis_sim family / internal realized-stat key. The
# family names line up with both `tennis_sim.prob_over` families AND the keys
# `edge/data/tennis.py:realized_for_date` resolves, so this doubles as stat_key.
STAT_KEY = {
    "Total Games": "total_games",
    "Games Won": "games_won",
    "Total Sets": "total_sets",
    "Sets Won": "sets_won",
    "Aces": "aces",
    "Double Faults": "double_faults",
    "Break Points Won": "break_points_won",
}

# The once-per-match build result the enricher hands into `stats` (spec §4.1).
BuiltMatchSim = namedtuple("BuiltMatchSim", [
    "sim",          # tennis_sim.MatchSim | None (None -> enricher skips pricing)
    "pA_serve", "pB_serve",       # re-centered serve-point-wins fed to the sim
    "ace_A", "df_A", "ace_B", "df_B",   # surface-weighted per-service-point rates
    "p_bc",         # Barnett-Clarke implied match-win (pre-anchor)
    "p_target",     # logit-blended anchor target (None when not anchored)
    "match_win",    # the sim's closed-form match-win for A (== p_target anchored)
    "anchored",     # bool -- False emits a data_gap; GATE #7 withholds live (T5)
    "tour", "best_of", "data_gaps",
])
# T5 CONTRACT (GATE #7, audit note): `anchored=False` still returns a fully
# priceable sim (deliberate -- offline calibration/backtest needs un-anchored
# sims). The enricher MUST check `built.anchored` and withhold LIVE pricing
# when False; the data_gap string is advisory, not enforcement. This is the
# one gate whose enforcement lives in T5 rather than structurally here (the
# missing-profile GATE #8 path returns sim=None and cannot be skipped).

_DEFAULT_BEST_OF = 3   # ATP v1 default when the format is unknown (most matches)


def classify(prop_type):
    """Map a raw or canonical prop label to its canonical tennis market string,
    or None when this projector can't price it. Runs the label through
    `sources.canonical_stat` first so a raw board alias (e.g. 'games played')
    resolves, then gates on membership in PROJECTABLE."""
    if prop_type is None:
        return None
    canon = sources.canonical_stat(prop_type)
    return canon if canon in PROJECTABLE else None


def _profile_rate(profile, key):
    """A per-player rate off a rolling-rates / serve-rates profile dict, or None
    when absent (never fabricated as 0)."""
    if not profile:
        return None
    v = profile.get(key)
    return None if v is None else float(v)


def build_match_sim(player_profile, opp_profile, surface, best_of, elo_anchor,
                    tour="atp", seed=0, n=20000, super_tiebreak_final=False):
    """Run the full model pipeline ONCE for a match and return a `BuiltMatchSim`
    (spec §4.1/M4 -- the enricher calls this once per match with a canonical
    player order + match-key seed, caches the result, and hands `sim` into every
    prop's `stats`). Player A = `player_profile`, player B = `opp_profile`; each
    is a rolling-rates dict {serve_point_win, return_point_win, ace_rate, df_rate,
    n_matches} (any rate may be None -> shrinks to the tour prior).

    Pipeline: Efron-Morris shrink each rate toward the tour prior -> Barnett-
    Clarke opponent combine for (pA_serve, pB_serve) -> ATP surface weighting of
    the ace rates -> Elo-anchor logit-blend re-centering (`ctx.anchor_recenter`)
    -> one `tennis_sim.simulate_match`.

    `elo_anchor` = P(A beats B) from the offline-mirror Elo (spec §5.1/M2). When
    None the params are NOT re-centered (raw Barnett-Clarke) and a not-anchored
    data_gap is appended -- GATE #7: T5 withholds live pricing on that match; T3
    just surfaces the flag. A missing player/opponent profile -> sim=None + a gap
    (fail-soft skip, GATE #8)."""
    tour = ctx.normalize_tour(tour)
    priors = ctx.priors_for(tour)
    data_gaps = []

    if not player_profile or not opp_profile:
        data_gaps.append("no opponent profile: skip (GATE #8)")
        return BuiltMatchSim(
            sim=None, pA_serve=None, pB_serve=None, ace_A=None, df_A=None,
            ace_B=None, df_B=None, p_bc=None, p_target=None, match_win=None,
            anchored=False, tour=tour, best_of=best_of, data_gaps=data_gaps)

    if best_of not in (1, 3, 5):
        data_gaps.append(f"best_of {best_of!r} unknown: default {_DEFAULT_BEST_OF}")
        best_of = _DEFAULT_BEST_OF

    def _n_for(profile, rate_key):
        """Effective sample size for one rate: the data layer's per-rate count
        (n_serve/n_return/n_ace/n_df -- rows that actually carried that stat,
        audit fix: len(rows) over-weighted sparse-coverage windows) when
        present, else the legacy n_matches."""
        per_rate = {"serve_point_win": "n_serve", "return_point_win": "n_return",
                    "ace_rate": "n_ace", "df_rate": "n_df"}[rate_key]
        v = profile.get(per_rate)
        if v is None:
            v = profile.get("n_matches")
        return int(v or 0)

    def _shrunk(profile, rate_key, prior, k, label):
        """Shrink one rate toward `prior`; a missing observation falls back to
        the prior AND flags a data_gap (audit fix -- a pure-prior price was
        previously indistinguishable from a data-rich one)."""
        obs = _profile_rate(profile, rate_key)
        if obs is None or _n_for(profile, rate_key) == 0:
            data_gaps.append(f"no {label}: tour prior")
        return ctx.shrink_rate(obs, _n_for(profile, rate_key), prior, k)

    # 1. Efron-Morris shrink each player's serve/return toward the tour prior.
    serve_a = _shrunk(player_profile, "serve_point_win", priors["serve"],
                      ctx.K_SERVE, "serve rate (A)")
    return_a = _shrunk(player_profile, "return_point_win", priors["return"],
                       ctx.K_SERVE, "return rate (A)")
    serve_b = _shrunk(opp_profile, "serve_point_win", priors["serve"],
                      ctx.K_SERVE, "serve rate (B)")
    return_b = _shrunk(opp_profile, "return_point_win", priors["return"],
                       ctx.K_SERVE, "return rate (B)")

    # 2. Barnett-Clarke combine (own serve vs the specific opponent's return).
    pA_serve = ctx.clamp_serve(ctx.barnett_clarke_serve(serve_a, return_b, priors))
    pB_serve = ctx.clamp_serve(ctx.barnett_clarke_serve(serve_b, return_a, priors))

    # 3. Ace/DF: shrink toward the SURFACE-MAPPED tour prior (audit fix: the
    # observation comes from a surface-gated window and already carries the
    # surface effect, so the multiplier maps only the PRIOR onto the surface --
    # post-multiplying the shrunk rate double-applied it, ~14% clay bias).
    surf_mult = ctx.surface_ace_mult(surface, tour)
    ace_prior = priors["ace"] * surf_mult
    ace_A = ctx.clamp_ace(_shrunk(player_profile, "ace_rate", ace_prior,
                                  ctx.K_ACE, "ace rate (A)"))
    ace_B = ctx.clamp_ace(_shrunk(opp_profile, "ace_rate", ace_prior,
                                  ctx.K_ACE, "ace rate (B)"))
    df_A = ctx.clamp_df(_shrunk(player_profile, "df_rate", priors["df"],
                                ctx.K_ACE, "df rate (A)"))
    df_B = ctx.clamp_df(_shrunk(opp_profile, "df_rate", priors["df"],
                                ctx.K_ACE, "df rate (B)"))

    # 4. Elo-anchor re-centering (spec §5.1/M2) -- the subtle bit. The flag is
    # threaded through so the anchor solves against the SAME deciding-set
    # treatment the sim prices (audit fix: solving the regular-set form under a
    # super-TB sim left match_win points off p_target).
    p_bc = ctx.implied_match_win(pA_serve, pB_serve, best_of,
                                 super_tiebreak_final)
    if elo_anchor is None:
        anchored = False
        p_target = None
        data_gaps.append("no Elo anchor: NOT anchored (GATE #7 -- withhold live)")
    else:
        anchored = True
        pA_serve, pB_serve, p_bc, p_target, _delta = ctx.anchor_recenter(
            pA_serve, pB_serve, best_of, float(elo_anchor),
            super_tiebreak_final=super_tiebreak_final)

    sim = tennis_sim.simulate_match(
        pA_serve, pB_serve, best_of, ace_A, df_A, ace_B, df_B,
        seed=seed, n=n, super_tiebreak_final=super_tiebreak_final)
    if sim.clamped:
        # Anchoring can push a serve-point-win below the surface-boosted ace
        # rate; the sim clamps to preserve the decomposition. Surface it in the
        # designed channel (audit fix) so T5/skill see the degraded ace price.
        data_gaps.append("ace/df rate clamped vs serve-point-win (sim.clamped)")

    return BuiltMatchSim(
        sim=sim, pA_serve=pA_serve, pB_serve=pB_serve,
        ace_A=ace_A, df_A=df_A, ace_B=ace_B, df_B=df_B,
        p_bc=p_bc, p_target=p_target, match_win=sim.match_win_prob,
        anchored=anchored, tour=tour, best_of=best_of, data_gaps=data_gaps)


def _family_series(sim, family, player):
    """The per-replicate value list for `family` and subject `player` off a
    `MatchSim` -- the source `mu` is averaged from. Uses the sim's public
    per-replicate arrays only (the symmetric total_* families ignore `player`).
    For total_sets/sets_won the MC mean matches the exact closed-form `prob_over`
    to MC precision (sets take 2-3 integer values, negligible noise)."""
    if family == "total_games":
        return [a + b for a, b in zip(sim.games_A, sim.games_B)]
    if family == "total_sets":
        return [a + b for a, b in zip(sim.sets_A, sim.sets_B)]
    by_player = {
        "games_won": (sim.games_A, sim.games_B),
        "sets_won": (sim.sets_A, sim.sets_B),
        "aces": (sim.aces_A, sim.aces_B),
        "double_faults": (sim.dfs_A, sim.dfs_B),
        "break_points_won": (sim.bp_won_A, sim.bp_won_B),
    }
    arr_a, arr_b = by_player[family]
    return arr_a if player == "A" else arr_b


def project(prop, stats):
    """Pure projection off the PRE-BUILT once-per-match sim (spec §4.1/M4 -- does
    NOT re-simulate). Returns {mu, prob_over, variance_class, data_gaps}, or None
    (fail-soft) when the prop is not projectable or no sim was built.

    stats:
      sim:       tennis_sim.MatchSim | None   the once-per-match distribution
                 (from `build_match_sim`); None -> return None (skip, the
                 enricher couldn't resolve the opponent/anchor, GATE #8).
      player:    'A' | 'B'   which side of the sim the subject player is
                 (default 'A'); selects the per-player family arrays.
      data_gaps: list[str]   build-time gaps (e.g. not-anchored) folded into the
                 returned gaps.
    """
    prop_type = prop["prop_type"]
    canon = classify(prop_type)
    if canon is None:
        return None
    sim = stats.get("sim")
    if sim is None:
        return None

    player = stats.get("player", "A")
    if player not in ("A", "B"):
        # A wrong subject marker is an ENRICHER BUG, not a data condition --
        # silently coercing to 'A' priced the WRONG side of the match (audit
        # fix). Raise loudly (same contract as tennis_sim.prob_over) so T5's
        # tests catch the wiring error instead of shipping mispriced props.
        raise ValueError(f"stats['player'] must be 'A' or 'B' (got {player!r})")
    line = prop["line"]
    family = STAT_KEY[canon]
    data_gaps = list(stats.get("data_gaps") or [])

    series = _family_series(sim, family, player)
    mu = sum(series) / sim.n
    prob = tennis_sim.prob_over(sim, line, family, player)
    return {"mu": mu, "prob_over": prob,
            "variance_class": ctx.variance_for(canon), "data_gaps": data_gaps}


# The registry.Projector INSTANCE T5 registers with `PROJECTORS['tennis'] =
# tennis.PROJECTOR`. Exported here but deliberately NOT registered (T5 lands it
# together with the enricher so tennis is never registered-but-inert).
PROJECTOR = Projector(classify=classify, project=project,
                      projectable=PROJECTABLE, stat_key=STAT_KEY)
