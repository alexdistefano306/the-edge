"""WNBA league averages, small-sample shrinkage, and clamped matchup
multipliers (spec Sec 4.2.2). Mirrors edge/projection/context.py's discipline:
every multiplier defaults to 1.0 (neutral) when its input is missing, and every
multiplier is clamped so noisy small-sample opponent/environment data can't swing
a projection wildly. Priors/K/clamps are the spec's exact values; the two
minutes-shrink constants and the per-stat env exponents are documented judgment
calls (see the comments) since the spec fixes the formula but not those scalars.
"""
from edge.projection.context import shrink   # (obs*n + prior*pseudo)/(n+pseudo)

# --- league per-minute priors (spec Sec 4.2.2, 2023-25, confirmed to 3-4 sig
# figs on 14,533 played player-games) -----------------------------------------
PER_MIN_PRIOR = {
    "points": 0.409,
    "rebounds": 0.170,
    "assists": 0.101,
    "threes": 0.039,
    "steals": 0.036,
    "blocks": 0.020,
    "turnovers": 0.065,
}
TEAM_AVG_TOTAL = 82.2      # league-average team total (the env_mult denominator)
LEAGUE_DRTG = 100.0        # neutral league defensive rating (points allowed / 100
                           # possessions); DRtg data has no feed yet, so opp_drtg
                           # is neutral 1.0 in practice -- this only anchors the
                           # ratio if/when a DRtg source lands.

# --- shrinkage pseudo-minutes K (spec Sec 4.2.2). stl/blk/TO fall in the spec's
# documented 55-70 band; 60 is the chosen in-band value. ----------------------
K_STAT = {
    "points": 70,
    "rebounds": 47,
    "assists": 60,
    "threes": 69,
    "steals": 60,
    "blocks": 60,
    "turnovers": 60,
}
K_DEFAULT = 60
# Expansion / first-~10-games regime: K x ~1.5 (spec Sec 4.2.2). Auto-detected by
# the projector when games < EXPANSION_GAMES unless an explicit flag overrides.
EXPANSION_K_MULT = 1.5
EXPANSION_GAMES = 10

# --- E[min] shrink scalars (JUDGMENT CALL) -----------------------------------
# The spec fixes E[min] = shrink(season_mean_min_among_played) - blowout_haircut
# but does NOT give the shrink's role prior or pseudo-count. Minutes are the most
# reliable input (split-half reliability 0.978 per the research), so the shrink is
# deliberately LIGHT: a small pseudo of 2 games toward a neutral league-average
# minutes-among-played prior of ~20 min (a 40-min game, ~8-9 rotation players ->
# roughly 20 min average among those who log minutes). A real season sample
# dominates within a couple of games; the prior only steadies a 1-2 game / early
# expansion sample. Documented as a v1 choice pending a minutes-reliability audit.
MIN_ROLE_PRIOR = 20.0
MIN_PSEUDO_GAMES = 2.0

# --- env_mult exponent alpha per stat (spec: ~0.9 points, ~0.5 reb/ast) -------
# "1.0-ish for others" is ambiguous; interpreted conservatively -- scoring stats
# (points, made 3s) track the team total most (alpha 0.9), while volume/defensive
# counting stats scale only mildly with the implied total (alpha 0.5, matching
# reb/ast) rather than ~1.0, since steals/blocks/turnovers do not track a team's
# own scoring environment strongly. The [0.85, 1.20] clamp bounds it either way.
ENV_ALPHA = {
    "points": 0.9,
    "threes": 0.9,
    "rebounds": 0.5,
    "assists": 0.5,
    "steals": 0.5,
    "blocks": 0.5,
    "turnovers": 0.5,
}
ENV_ALPHA_DEFAULT = 0.5

# --- clamps (spec Sec 4.2.2) --------------------------------------------------
ENV_CLAMP = (0.85, 1.20)
DRTG_CLAMP = (0.85, 1.18)
# Teammate-out residual: flat x1.03 per top-rotation teammate OUT, capped ~1.06.
# UNVERIFIED MAGNITUDE (spec Sec 8 gate): the flat 1.03 and the "does not scale
# with the departed star's usage" sub-claim are pending a 2026 with/without-star
# re-run. Ship v1 flat + clamped; do NOT invent a usage-scaled version.
TEAMMATE_STEP = 1.03
TEAMMATE_CAP = 1.06


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def shrink_rate(obs_count, minutes_played, prior_per_min, k):
    """Per-minute rate regressed toward the league per-minute prior by pseudo-
    minutes K: rate = (obs_count + prior_per_min*K) / (minutes_played + K)
    (spec Sec 4.2.2). Zero/absent minutes -> the prior (K dominates)."""
    denom = (minutes_played or 0.0) + k
    if denom <= 0:
        return prior_per_min
    return ((obs_count or 0) + prior_per_min * k) / denom


def expected_minutes(season_min_mean, games, proj_margin=None,
                     starter_promotion=False, starter_mean_min=None,
                     recent_min_mean=None, recent_games=0,
                     prior=MIN_ROLE_PRIOR, pseudo=MIN_PSEUDO_GAMES):
    """E[min] = (recent-window re-projection of minutes) minus the blowout
    haircut (spec Sec 4.2.2).

    Minutes are the single most reliable projection input, but a WHOLE-season
    mean lags a mid-season role change: a bench->starter riser keeps a stale-low
    average and gets phantom UNDERs. So the primary role signal is the recent
    window: `recent_min_mean` (the mean minutes over the last few games, from
    edge.data.wnba.recent_minutes) is treated as the OBSERVATION and the season
    mean as the PRIOR, in a SINGLE shrink --

        E[min] = shrink(recent_min_mean, recent_games, prior=season_min_mean,
                        pseudo=MIN_PSEUDO_GAMES)

    A stable role (recent ~= season) is ~unchanged; a small/noisy window leans
    the season mean; a genuine riser lifts E[min] toward the recent role. The
    season mean is NOT additionally shrunk toward the neutral role prior here --
    that would double-shrink (recent is the observation, season is already the
    prior).

    `recent_min_mean is None` (no games, so no recent signal) falls back to the
    original whole-season path -- shrink(season_min_mean, games, MIN_ROLE_PRIOR,
    MIN_PSEUDO_GAMES) -- byte-identical to pre-fix behavior.

    On an EXPLICIT starter promotion with a supplied starter-game mean
    (`starter_mean_min`), that override still wins (re-project off the player's
    own starter-game distribution, shrunk to the neutral role prior as before);
    the recent-window path is the default when starter_mean_min is None (which it
    always is at the current scan layer). Per-minute rates are unchanged either
    way -- only the opportunity term moves.

    The blowout haircut -min(3.5, 0.20*max(0, |proj_margin| - 10)) keys off the
    signed pre-game spread (|.| since proj_margin is signed). It is GATED on odds
    availability by the caller: proj_margin is None when the ESPN slate has no
    odds yet, and then no haircut is applied (and the caller flags a data_gap)."""
    if starter_promotion and starter_mean_min is not None:
        e = shrink(starter_mean_min, games, prior, pseudo)
    elif recent_min_mean is not None:
        e = shrink(recent_min_mean, recent_games, season_min_mean, pseudo)
    else:
        e = shrink(season_min_mean, games, prior, pseudo)
    if proj_margin is not None:
        e -= min(3.5, 0.20 * max(0.0, abs(proj_margin) - 10.0))
    return max(0.0, e)


def env_mult(implied_team_total, alpha):
    """Game-environment multiplier (implied_team_total / 82.2)^alpha, clamped to
    [0.85, 1.20]. Neutral 1.0 exactly at the league-average total. Caller passes
    1.0 (neutral) directly when there is no odds market (this fn is only reached
    with a real total)."""
    if not implied_team_total or implied_team_total <= 0:
        return 1.0
    return _clamp((implied_team_total / TEAM_AVG_TOTAL) ** alpha, *ENV_CLAMP)


def drtg_factor(opp_drtg, league_drtg=LEAGUE_DRTG):
    """Opponent overall defensive-rating multiplier, clamped to [0.85, 1.18].
    Neutral 1.0 when opp_drtg is missing (no DRtg feed exists yet -- the caller
    flags a data_gap). Overall DRtg only; position-specific DvP is refuted (spec
    Sec 4.2.2 / research)."""
    if not opp_drtg or not league_drtg:
        return 1.0
    return _clamp(opp_drtg / league_drtg, *DRTG_CLAMP)


def teammate_out_mult(n_out):
    """Residual-rate bump for top-rotation teammates OUT: flat TEAMMATE_STEP per
    body, capped at TEAMMATE_CAP. UNVERIFIED MAGNITUDE (spec Sec 8) -- clamped and
    flagged pending the 2026 with/without-star re-run; not usage-scaled in v1."""
    n = int(n_out or 0)
    if n <= 0:
        return 1.0
    return min(TEAMMATE_STEP ** n, TEAMMATE_CAP)
