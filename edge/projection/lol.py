"""LoL v1 per-player kill/assist projection model (spec 2026-07-14 §4.3 + §9,
the Opus red-team resolutions). Builds a per-map team kill ENVIRONMENT from the
per-map win probability and the team's shrunk won/lost kill rates, splits it by
the player's shrunk role share, and prices each live DFS market through the
distribution the spec mandates for it:

  E[kills per map]    = TeamKillEnv * kshare_role_player
  E[assists per map]  = TeamKillEnv * (A/K) * ashare_role_player
  TeamKillEnv         = p_win_map*team_KPW + (1-p_win_map)*team_KPL   (REPLACE, MAJOR 6)

Distributions (spec §4.3):
  * Kills (Map 1)     -> count.prob_over near-Poisson `c` from lines.DISPERSION
                         ["Kills (Map 1)"] (conservative gate §5 -- NOT the
                         heteroscedastic vm(mu)).
  * Kills (Maps 1-2)  -> ANALYTIC NB: two iid maps combined into (mu_sum, c_sum)
                         via lol_context.combine_dispersion (per-map `c` from
                         DISPERSION["Kills (Maps 1-2)"], correlation rho), then
                         count.prob_over.
  * Assists (Maps 1-2)-> the UNDER-dispersed Binomial survival (edge.projection
                         .binom): n = round(2*TeamKillEnv*(A/K)) team assists,
                         p = the player's shrunk assist share. var/mean = 1-p < 1
                         by construction -- NEVER count.prob_over / NB (BLOCKER 1).

Every optional/external input fails soft to a neutral value and appends a
`data_gaps` string (the scan-enricher contract, mirroring wnba.py): a missing
series price -> neutral p_win_map 0.5; missing team KPW/KPL -> the league
constants; a missing player share -> the role prior. The projector is PURE --
the L5 scan branch (edge/data/lol.py) fetches history / schedule / series prices
and hands them in via `stats`; this module only does math. Returns None only when
the prop is not projectable or the role is unknown (no share prior selectable).
"""
from edge.devig_series import map_win_prob_from_series
from edge.intake import variance_class
from edge.lines import DEFAULT_DISPERSION, DISPERSION
from edge.projection import binom, count
from edge.projection import lol_context as ctx

# canonical market strings sources.py emits (spec §4.3 / MAJOR 4). The enricher
# gate is `prop_type in projectable`, so these MUST be the canonical strings --
# bare "Kills"/"Assists" would silently drop the live markets.
_KILLS_MAP1 = "Kills (Map 1)"
_KILLS_MAPS12 = "Kills (Maps 1-2)"
_ASSISTS_MAPS12 = "Assists (Maps 1-2)"

PROJECTABLE = frozenset({_KILLS_MAPS12, _KILLS_MAP1, _ASSISTS_MAPS12})

# prop_type -> internal box-score stat name (the gamelog key edge/data/lol.py
# aggregates; both kills props share the "kills" key, differing only by map span).
STAT_KEY = {
    _KILLS_MAP1: "kills",
    _KILLS_MAPS12: "kills",
    _ASSISTS_MAPS12: "assists",
}

_NEUTRAL_P_WIN = 0.5


def classify(prop_type):
    """Prop family ('kills' or 'assists'), used to pick the distribution branch.
    None for a prop this projector does not handle."""
    if prop_type in (_KILLS_MAP1, _KILLS_MAPS12):
        return "kills"
    if prop_type == _ASSISTS_MAPS12:
        return "assists"
    return None


def _resolve_p_win_map(stats, data_gaps):
    """Per-map win probability: a supplied real per-map price first, else invert
    the devigged series price via devig_series, else neutral 0.5 + a gap. A
    playAll / non-{1,3,5} format is NOT a best-of (no polynomial to invert) ->
    neutral + gap, never a crash from devig_series raising."""
    price = stats.get("p_win_map")
    if price is not None:
        return ctx.clamp_p(float(price))
    series_p = stats.get("series_p")
    best_of = stats.get("best_of")
    if series_p is not None and best_of in (1, 3, 5):
        return ctx.clamp_p(map_win_prob_from_series(float(series_p), int(best_of)))
    if series_p is None:
        data_gaps.append("no series_p / per-map price: p_win_map neutral 0.5")
    else:
        data_gaps.append(
            f"best_of {best_of!r} not a best-of (playAll/other): p_win_map neutral 0.5")
    return _NEUTRAL_P_WIN


def _resolve_team_rate(obs, n, prior, label, data_gaps):
    """Team KPW or KPL: the team's own shrunk (toward the league constant) rate,
    or the league constant + a gap when absent."""
    if obs is None:
        data_gaps.append(f"no {label}: league constant")
        return prior
    return ctx.clamp_team_rate(ctx.shrink_team_rate(float(obs), n, prior))


def _resolve_share(obs, n, prior, k, label, data_gaps):
    """Player kill/assist share: the shrunk-toward-role-prior share, or the role
    prior + a gap when the observed share is absent."""
    if obs is None:
        data_gaps.append(f"no {label}: role prior")
        return ctx.clamp_share(prior)
    return ctx.clamp_share(ctx.shrink_share(float(obs), n, prior, k))


def project(prop, stats):
    """Pure projection from pre-fetched `stats`. Returns
    {mu, prob_over, variance_class, data_gaps}, or None (prop not projectable, or
    an unknown role with no selectable share prior).

    stats:
      role:              str    top/jng/mid/bot/sup (aliases normalized); unknown
                                 -> None (not projectable)
      player_kshare_obs: float | None  observed kill share (player kills / team
                                 kills); None -> role prior + gap
      player_ashare_obs: float | None  observed assist share; None -> role prior + gap
      n_maps:            int    player's map sample for share shrinkage (default 0
                                 -> prior dominates)
      team_KPW:          float | None  team's own kills-per-WON-map; None -> league
                                 KPW + gap
      team_KPL:          float | None  team's own kills-per-LOST-map; None -> league
                                 KPL + gap
      team_maps:         int    team's map sample for KPW/KPL shrinkage (default 0)
      series_p:          float | None  devigged P(win the SERIES); None (and no
                                 p_win_map) -> neutral + gap
      best_of:           int | None    1/3/5 (a playAll/other format is not
                                 invertible -> neutral + gap)
      p_win_map:         float | None  a real per-map win price (overrides
                                 series_p/best_of when present)
      team_kills_est:    float | None  per-map team-kills estimate enabling the
                                 state-dependent bot/jungle kill-share tweak
                                 (optional; absent -> flat role priors)
    """
    prop_type = prop["prop_type"]
    if prop_type not in PROJECTABLE:
        return None
    role = ctx.normalize_role(stats.get("role"))
    if role is None:
        return None

    line = prop["line"]
    data_gaps = []
    n_maps = int(stats.get("n_maps") or 0)

    p_win_map = _resolve_p_win_map(stats, data_gaps)
    team_kpw = _resolve_team_rate(stats.get("team_KPW"), int(stats.get("team_maps") or 0),
                                  ctx.KPW, "team_KPW", data_gaps)
    team_kpl = _resolve_team_rate(stats.get("team_KPL"), int(stats.get("team_maps") or 0),
                                  ctx.KPL, "team_KPL", data_gaps)
    team_kill_env = ctx.team_kill_env(p_win_map, team_kpw, team_kpl)

    vc = variance_class(prop_type, "lol")
    family = classify(prop_type)

    if family == "kills":
        prior = ctx.kill_share_prior(role, stats.get("team_kills_est"))
        kshare = _resolve_share(stats.get("player_kshare_obs"), n_maps, prior,
                                ctx.K_KSHARE[role], "kill-share", data_gaps)
        mu_map = team_kill_env * kshare
        if prop_type == _KILLS_MAP1:
            c = DISPERSION.get(_KILLS_MAP1, DEFAULT_DISPERSION)
            return {"mu": mu_map, "prob_over": count.prob_over(line, mu_map, c),
                    "variance_class": vc, "data_gaps": data_gaps}
        # Kills (Maps 1-2): two iid maps (mu1 == mu2 == mu_map when per-map win
        # probs aren't separately known -- spec §4.3), combined analytically.
        c_map = DISPERSION.get(_KILLS_MAPS12, DEFAULT_DISPERSION)
        mu_sum = mu_map + mu_map
        c_sum = ctx.combine_dispersion(mu_map, mu_map, c_map, ctx.RHO)
        return {"mu": mu_sum, "prob_over": count.prob_over(line, mu_sum, c_sum),
                "variance_class": vc, "data_gaps": data_gaps}

    # family == "assists": Assists (Maps 1-2) via the under-dispersed Binomial.
    prior = ctx.assist_share_prior(role)
    ashare = _resolve_share(stats.get("player_ashare_obs"), n_maps, prior,
                            ctx.K_ASHARE[role], "assist-share", data_gaps)
    n = max(0, round(2.0 * team_kill_env * ctx.AK))   # E[team assists over 2 maps]
    mu = binom.mean(n, ashare)
    return {"mu": mu, "prob_over": binom.prob_over(line, n, ashare),
            "variance_class": vc, "data_gaps": data_gaps}
