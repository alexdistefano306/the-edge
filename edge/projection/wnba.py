"""WNBA v1 per-player projection model (spec Sec 4.2.2). Assembles a per-stat
mean from expected minutes x a shrunk per-minute rate x clamped matchup
multipliers, then prices it through the dispersion-aware count survival
(edge/projection/count.py, NB/Poisson) for single stats and through the shared-
minutes Monte-Carlo scorer (edge/projection/combo.py) for combos + PP Fantasy
Score.

Every external/optional input fails soft to a neutral multiplier and appends a
`data_gaps` string (the scan enricher contract): missing game-line odds -> env
and blowout haircut run neutral; missing opponent DRtg -> neutral. The projector
is pure -- the W4 scan branch fetches season rates / game lines / injuries and
hands them in via `stats`; this module only does math.

Distributions (spec Sec 4.2.2): Points = NB off the direct 0.409 per-minute rate
(c from lines.DISPERSION); Rebounds = mild NB; Assists = NB; 3PM = mild NB off the
direct 0.039 made-threes rate (NOT Binomial(3PA, 3P%) -- attempts aren't in the
v1 data); steals/blocks/turnovers = Poisson (they appear only as Fantasy-Score
components in v1). Combos + Fantasy Score are jointly simulated on ONE shared
minutes draw so components co-move through minutes (never convolved as
independent marginals)."""
from edge.intake import variance_class
from edge.lines import dispersion_c
from edge.projection import combo, count
from edge.projection import wnba_context as ctx

# prop_type -> box-score stat key (the single-stat gamelog keys; combos are
# composite and grade off calib.REALIZED, so they are NOT in stat_key -- mirrors
# MLB's stat_key holding only its single stats).
STAT_KEY = {
    "Points": "points",
    "Rebounds": "rebounds",
    "Assists": "assists",
    "3-Pointers Made": "threes",
}

# combo prop_type -> linear formula over box-score stat keys.
COMBO_FORMULAS = {
    "Pts+Rebs+Asts": {"points": 1, "rebounds": 1, "assists": 1},
    "Pts+Rebs": {"points": 1, "rebounds": 1},
    "Pts+Asts": {"points": 1, "assists": 1},
    "Rebs+Asts": {"rebounds": 1, "assists": 1},
}

# PP Fantasy Score (spec Sec 4.2.2; OT included). Settlement-grading is GATED on a
# one-time first-party confirm of the live WNBA PP board (spec Sec 8) -- the
# projection is still produced here; calib.REALIZED intentionally omits it so it
# is not auto-settled until confirmed.
FANTASY_FORMULA = {"points": 1, "rebounds": 1.2, "assists": 1.5,
                   "steals": 3, "blocks": 3, "turnovers": -1}

_FANTASY_PROP = "Fantasy Score"

PROJECTABLE = frozenset(
    set(STAT_KEY) | set(COMBO_FORMULAS) | {_FANTASY_PROP})

# stat key -> canonical prop_type for its dispersion c (single-stat priors read via
# lines.dispersion_c(prop, "wnba"); stats absent there default to Poisson).
_STAT_DISPERSION_PROP = {
    "points": "Points",
    "rebounds": "Rebounds",
    "assists": "Assists",
    "threes": "3-Pointers Made",
}

# Monte-Carlo combo settings. minutes_dist is a Normal around E[min] with an
# assumed game-to-game std of ~5 min (documented v1 choice -- real per-player
# minutes std can be supplied via stats["minutes_sd"]), truncated to [0, 40] (a
# 40-min WNBA game, OT ignored for the minutes cap). A fixed seed makes every
# projection reproducible; different prop formulas/rates still explore
# independently because the score differs, not the seed.
MINUTES_SD = 5.0
MINUTES_CAP = 40.0
COMBO_N = 20000
COMBO_SEED = 20260713


def project_wnba_stat(rate_per_min, e_min, env_mult=1.0, drtg_mult=1.0,
                      teammate_mult=1.0):
    """mu = E[min] * per-minute rate * PI(clamped multipliers) (spec Sec 4.2.2)."""
    return e_min * rate_per_min * env_mult * drtg_mult * teammate_mult


def wnba_prob_over(line, rate_per_min, e_min, c=1.0, env_mult=1.0, drtg_mult=1.0,
                   teammate_mult=1.0):
    """P(stat > line) for a single count stat under dispersion c (NB when c>1,
    Poisson otherwise -- edge.projection.count)."""
    mu = project_wnba_stat(rate_per_min, e_min, env_mult, drtg_mult, teammate_mult)
    return count.prob_over(line, mu, c)


def classify(prop_type):
    """Prop family. WNBA uses ONE season-rate game log for every prop, so this is
    informational (the family) rather than a game-log selector like MLB's."""
    if prop_type == _FANTASY_PROP:
        return "fantasy"
    if prop_type in COMBO_FORMULAS:
        return "combo"
    return "single"


def _denominator(rates):
    """(minutes_played, games) shared across every stat's season sub-dict (see
    edge.data.wnba.reduce_season_games) -- read off the first present stat, or
    None when there is no rate data at all."""
    for sub in rates.values():
        if sub:
            return float(sub.get("minutes_played", 0.0) or 0.0), \
                int(sub.get("games", 0) or 0)
    return None


def project(prop, stats):
    """Pure projection from pre-fetched `stats` (spec Sec 4.2.2). Returns
    {mu, prob_over, variance_class, data_gaps} or None (prop not projectable, or
    no rate data).

    stats:
      rates: {stat_key: {count, minutes_played, games}}  (season_to_date_rates)
      implied_team_total: float | None   (None -> env neutral + data_gap)
      proj_margin:        float | None   (None -> no blowout haircut + data_gap)
      opp_drtg:           float | None   (None -> DRtg neutral + data_gap)
      teammates_out:      int            (top-rotation teammates OUT; default 0)
      starter_promotion:  bool           (default False)
      starter_mean_min:   float | None   (player's starter-game mean min)
      recent_min_mean:    float | None   (mean min over the last few games; the
                             recent-window role signal -- None -> season-mean path)
      recent_games:       int            (games in that recent window; default 0)
      minutes_sd:         float | None   (combo minutes std; default MINUTES_SD)
      expansion:          bool | None    (None -> auto: games < EXPANSION_GAMES)
    """
    prop_type = prop["prop_type"]
    if prop_type not in PROJECTABLE:
        return None
    rates = stats.get("rates") or {}
    denom = _denominator(rates)
    if denom is None:
        return None
    minutes_played, games = denom
    if games <= 0:
        return None

    line = prop["line"]
    data_gaps = []

    implied = stats.get("implied_team_total")
    proj_margin = stats.get("proj_margin")
    opp_drtg = stats.get("opp_drtg")
    n_out = int(stats.get("teammates_out") or 0)
    starter_promotion = bool(stats.get("starter_promotion"))
    starter_mean_min = stats.get("starter_mean_min")
    recent_min_mean = stats.get("recent_min_mean")
    recent_games = int(stats.get("recent_games") or 0)
    minutes_sd = stats.get("minutes_sd") or MINUTES_SD
    expansion = stats.get("expansion")
    if expansion is None:
        expansion = games < ctx.EXPANSION_GAMES

    if proj_margin is None:
        data_gaps.append("no game line: blowout haircut neutral")
    if implied is None:
        data_gaps.append("no game line: env_mult neutral")
    if opp_drtg is None:
        data_gaps.append("no opp DRtg: neutral")

    season_min_mean = minutes_played / games if games else 0.0
    e_min = ctx.expected_minutes(season_min_mean, games, proj_margin=proj_margin,
                                 starter_promotion=starter_promotion,
                                 starter_mean_min=starter_mean_min,
                                 recent_min_mean=recent_min_mean,
                                 recent_games=recent_games)
    drtg_mult = ctx.drtg_factor(opp_drtg)
    teammate_mult = ctx.teammate_out_mult(n_out)

    def adjusted_rate(stat_key):
        """Per-minute rate with the (clamped) multipliers folded in -- so a combo
        component fed to combo.simulate_over reaches the SAME per-replicate mean
        as the single-stat path (mult * rate * minutes)."""
        sub = rates.get(stat_key) or {}
        k = ctx.K_STAT.get(stat_key, ctx.K_DEFAULT) * \
            (ctx.EXPANSION_K_MULT if expansion else 1.0)
        rate = ctx.shrink_rate(sub.get("count", 0),
                               sub.get("minutes_played", minutes_played),
                               ctx.PER_MIN_PRIOR.get(stat_key, 0.0), k)
        env = 1.0 if implied is None else \
            ctx.env_mult(implied, ctx.ENV_ALPHA.get(stat_key, ctx.ENV_ALPHA_DEFAULT))
        return rate * env * drtg_mult * teammate_mult

    vc = variance_class(prop_type, "wnba")

    if prop_type in STAT_KEY:
        stat_key = STAT_KEY[prop_type]
        mu = adjusted_rate(stat_key) * e_min
        c = dispersion_c(prop_type, "wnba")
        return {"mu": mu, "prob_over": count.prob_over(line, mu, c),
                "variance_class": vc, "data_gaps": data_gaps}

    # combo / Fantasy Score: shared-minutes Monte-Carlo (spec Sec 4.1.7).
    formula = FANTASY_FORMULA if prop_type == _FANTASY_PROP \
        else COMBO_FORMULAS[prop_type]
    components = {sk: adjusted_rate(sk) for sk in formula}
    c_by_stat = {sk: dispersion_c(_STAT_DISPERSION_PROP.get(sk), "wnba")
                 for sk in formula}

    def minutes_dist(rng):
        return min(MINUTES_CAP, max(0.0, rng.gauss(e_min, minutes_sd)))

    prob = combo.simulate_over(line, components, formula, minutes_dist,
                               c_by_stat=c_by_stat, n=COMBO_N, seed=COMBO_SEED)
    # mu = E[score] = sum_i weight_i * adjusted_rate_i * E[min] (linearity; the
    # MC only prices the tail P(over), not the mean).
    mu = sum(w * components[sk] * e_min for sk, w in formula.items())
    return {"mu": mu, "prob_over": prob, "variance_class": vc,
            "data_gaps": data_gaps}
