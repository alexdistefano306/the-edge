"""CS2 v1 per-player kill/headshot projection model (research: docs/research/
2026-07-12-projection-predictors-addendum.md, CS2 section). Analogue of
edge/projection/lol.py. The core identity is

    kills_map = KPR_adj * E[Rounds](W_map)

where E[Rounds] comes from cs2_rounds.expected_rounds (no book prices rounds, so
it is modeled from the map win probability) and KPR_adj tilts the player's shrunk
per-round kill rate by the map win probability:

    KPR_adj = KPR_base * (1 + beta_win*(W_map - 0.5))          (cs2_context.kpr_adj)

The tilt and the round count pull in OPPOSITE directions for total kills: a big
favorite frags more per round (KPR_adj up) but plays fewer rounds (E[R] down), so
being a favorite is roughly kill-NEUTRAL for the mean and mainly cuts variance
(research "changes to pass-1", point 1). The tilt captures ONLY the per-round
effect; E[R] carries the round-count effect -- they must not be conflated.

Distributions (research CS2 section, task spec):
  * Kills (Map 1)     -> count.prob_over with per-map kills dispersion c from
                         lines.dispersion_c("Kills (Map 1)", "cs2") (mildly
                         OVER-dispersed, c~1.35-1.4, never Poisson-floored).
  * Kills (Maps 1-2)  -> ANALYTIC NB: two maps sharing W_map (v1 neutral -> equal
                         means) combined into (mu_sum, c_sum) via
                         cs2_context.combine_dispersion (per-map c, correlation
                         rho), then count.prob_over.
  * Headshots (Maps 1-2) -> COMPOUND over-dispersed: HS = kills*hs_share where
                         kills is over-dispersed, so HS is over-dispersed too.
                         cs2_context.compound_hs gives (E[HS], c_HS>1) by the law
                         of total variance, priced via count.prob_over. NEVER the
                         under-dispersed Binomial edge.projection.binom (that is
                         the LoL assists tool and is the wrong family here).

Fail-soft (the scan-enricher contract, mirroring lol.py): a missing series price
-> neutral W_map 0.5 + a data_gap; an unknown role -> the NEUTRAL priors + a gap
(CS2 KEEPS the row -- the data layer frequently can't tag role -- unlike LoL
which drops an unknown-role row); a missing player KPR/hs_share -> the role
prior + a gap. The projector is PURE: the scan branch (a later task, C3) fetches
history / series prices and hands them in via `stats`; this module only does
math. Returns None only when the prop is not projectable.
"""
from edge.devig_series import map_win_prob_from_series
from edge.intake import variance_class
from edge.lines import dispersion_c
from edge.projection import count
from edge.projection import cs2_context as ctx
from edge.projection.cs2_rounds import expected_rounds

# canonical market strings sources.py emits (confirmed live Underdog CS2 markets
# per recon). The enricher gate is `prop_type in projectable`, so these MUST be
# the canonical strings. "Kills (Map 1)" is priced as the single-map building
# block; "Kills (Maps 1-2)" and "Headshots (Maps 1-2)" are the confirmed live
# two-map markets.
_KILLS_MAP1 = "Kills (Map 1)"
_KILLS_MAPS12 = "Kills (Maps 1-2)"
_HEADSHOTS_MAPS12 = "Headshots (Maps 1-2)"

PROJECTABLE = frozenset({_KILLS_MAP1, _KILLS_MAPS12, _HEADSHOTS_MAPS12})

# prop_type -> internal box-score stat name (the gamelog key the C3 data adapter
# will aggregate; both kills props share the "kills" key, differing only by span).
STAT_KEY = {
    _KILLS_MAP1: "kills",
    _KILLS_MAPS12: "kills",
    _HEADSHOTS_MAPS12: "headshots",
}

_NEUTRAL_W_MAP = 0.5


def classify(prop_type):
    """Prop family ('kills' or 'headshots'), used to pick the distribution
    branch. None for a prop this projector does not handle."""
    if prop_type in (_KILLS_MAP1, _KILLS_MAPS12):
        return "kills"
    if prop_type == _HEADSHOTS_MAPS12:
        return "headshots"
    return None


def _resolve_w_map(stats, data_gaps):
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
        data_gaps.append("no series_p / per-map price: W_map neutral 0.5")
    else:
        data_gaps.append(
            f"best_of {best_of!r} not a best-of (playAll/other): W_map neutral 0.5")
    return _NEUTRAL_W_MAP


def _resolve_kpr_base(stats, role, data_gaps):
    """Player KPR baseline: the shrunk-in-round-space-toward-role-prior rate
    (clamped), or the role/neutral prior + a gap when the observed KPR is
    absent."""
    prior = ctx.kpr_prior(role)
    obs = stats.get("player_kpr_obs")
    if obs is None:
        data_gaps.append("no player KPR: role prior")
        return ctx.clamp_kpr(prior)
    r_obs = float(stats.get("player_rounds") or 0.0)
    return ctx.clamp_kpr(ctx.shrink_kpr(float(obs), r_obs, prior, ctx.k_kpr(role)))


def _resolve_hs_share(stats, role, data_gaps):
    """Player headshot-share: the shrunk-in-kill-space-toward-role-prior fraction
    (clamped to the open unit interval), or the role/neutral prior + a gap when
    the observed share is absent."""
    prior = ctx.hs_prior(role)
    obs = stats.get("player_hs_obs")
    if obs is None:
        data_gaps.append("no headshot-share: role prior")
        return ctx.clamp_hs_share(prior)
    kills_obs = float(stats.get("player_kills_sample") or 0.0)
    return ctx.clamp_hs_share(ctx.shrink_hs(float(obs), kills_obs, prior, ctx.HS_STRENGTH))


def _kills_two_map(kpr_base, w_map):
    """(mu_sum, c_sum) for the two-map kills sum. v1 neutral: both maps share the
    single W_map, so mu_map1 == mu_map2 and E[R] is the same for both -- the same
    iid two-map treatment LoL uses. Returns the per-map mu too (the headshot path
    needs the summed kills mean and its dispersion)."""
    e_r, _sd = expected_rounds(w_map)
    mu_map = ctx.kpr_adj(kpr_base, w_map) * e_r
    mu_sum = mu_map + mu_map
    c_map = dispersion_c(_KILLS_MAPS12, "cs2")
    c_sum = ctx.combine_dispersion(mu_map, mu_map, c_map, ctx.RHO)
    return mu_sum, c_sum


def project(prop, stats):
    """Pure projection from pre-fetched `stats`. Returns {mu, prob_over,
    variance_class, data_gaps}, or None when the prop is not projectable.

    stats:
      role:               str | None  awp/igl/rifler (aliases normalized);
                                       unknown/None -> NEUTRAL priors + a gap
                                       (row is KEPT, not dropped)
      player_kpr_obs:     float | None recency-weighted observed KPR (kills/
                                       rounds); None -> role prior + gap
      player_rounds:      float        weighted round sample for KPR shrinkage
                                       (default 0 -> prior dominates)
      player_hs_obs:      float | None observed headshot fraction; None -> role
                                       prior + gap
      player_kills_sample:float        kills sample for hs_share shrinkage
                                       (default 0 -> prior dominates)
      series_p:           float | None devigged P(win the SERIES); None (and no
                                       p_win_map) -> neutral W_map + gap
      best_of:            int | None   1/3/5 (a playAll/other format is not
                                       invertible -> neutral + gap)
      p_win_map:          float | None a real per-map win price (overrides
                                       series_p/best_of when present)
    """
    prop_type = prop["prop_type"]
    if prop_type not in PROJECTABLE:
        return None

    line = prop["line"]
    data_gaps = []

    role = ctx.normalize_role(stats.get("role"))
    if role is None and stats.get("role") is not None:
        data_gaps.append(f"unknown role {stats.get('role')!r}: neutral prior")
    elif role is None:
        data_gaps.append("no role: neutral prior")

    w_map = _resolve_w_map(stats, data_gaps)
    kpr_base = _resolve_kpr_base(stats, role, data_gaps)

    vc = variance_class(prop_type, "cs2")
    family = classify(prop_type)

    if family == "kills":
        if prop_type == _KILLS_MAP1:
            e_r, _sd = expected_rounds(w_map)
            mu_map = ctx.kpr_adj(kpr_base, w_map) * e_r
            c = dispersion_c(_KILLS_MAP1, "cs2")
            return {"mu": mu_map, "prob_over": count.prob_over(line, mu_map, c),
                    "variance_class": vc, "data_gaps": data_gaps}
        # Kills (Maps 1-2): analytic NB combine over the two-map sum.
        mu_sum, c_sum = _kills_two_map(kpr_base, w_map)
        return {"mu": mu_sum, "prob_over": count.prob_over(line, mu_sum, c_sum),
                "variance_class": vc, "data_gaps": data_gaps}

    # family == "headshots": Headshots (Maps 1-2) via the COMPOUND over-dispersed
    # thinning of the two-map kills (NOT the under-dispersed binom path).
    mu_sum, c_sum = _kills_two_map(kpr_base, w_map)
    hs_share = _resolve_hs_share(stats, role, data_gaps)
    e_hs, c_hs = ctx.compound_hs(mu_sum, c_sum, hs_share)
    return {"mu": e_hs, "prob_over": count.prob_over(line, e_hs, c_hs),
            "variance_class": vc, "data_gaps": data_gaps}
