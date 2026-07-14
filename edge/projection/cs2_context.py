"""CS2 league constants, small-sample shrinkage, and clamped rate/tilt helpers
(research: docs/research/2026-07-12-projection-predictors-addendum.md, CS2
section). Mirrors edge/projection/lol_context.py's discipline: every rate is
shrunk toward a role/league prior by sample size and clamped so a noisy small
sample can't swing a projection wildly, and a missing input fails soft to a
neutral value (the projector, not this module, appends the `data_gaps` string).

Numeric constants below are the addendum's v1 values where it pins them and
documented JUDGMENT CALLS where it does not (marked inline). They are shrinkage
targets / priors, recomputed from data when the historical pull lands.

Sources / judgment calls (see also the CS2 report at task hand-off):
  * KPR role priors 0.68 rifler / 0.63 AWP / 0.60 IGL -- ADDENDUM (pinned).
  * NEUTRAL_KPR 0.679 -- ADDENDUM (HLTV published average KPR; the fallback for
    an unknown role, which the data layer frequently can't supply).
  * hs_share priors 0.49 rifler=igl / 0.33 AWP, NEUTRAL_HS 0.47 -- addendum gives
    BANDS (riflers ~0.45-0.58, AWP ~0.25-0.42); the point values inside those
    bands are JUDGMENT CALLS. IGL shares the rifler value (hs_share is an
    AWP-vs-rifle property; IGL is a KPR discriminator, not an hs_share one).
    NEUTRAL_HS 0.47 is the ~4:1 rifler:AWP pooled average, JUDGMENT CALL.
  * BETA_WIN 0.20 -- addendum gives the PROVISIONAL range 0.15-0.25 (a fixed-
    effects regression is not yet run); 0.20 is the midpoint, a JUDGMENT CALL.
  * K_KPR 150 rifler/igl, 250 AWP (rounds); NEUTRAL_K_KPR 200 -- addendum band
    150-250 rounds, "high end for volatile/AWP roles". Split within the band is
    a JUDGMENT CALL.
  * HS_STRENGTH 300 kills -- addendum band 200-400; midpoint, JUDGMENT CALL.
  * RHO 0.15 -- the addendum gives NO CS2 cross-map kill correlation, so a small
    positive default (below LoL's 0.324; CS2 maps reset economy and rotate the
    pool, so they're more independent, but team-strength persists) -- JUDGMENT
    CALL, calibratable.
  * Clamp bands (KPR [0.30,1.20], hs_share (0.01,0.99), p (0.01,0.99)) --
    JUDGMENT CALLS (sane bounds), documented.
"""
import math

from edge.projection.context import shrink   # (obs*n + prior*pseudo)/(n+pseudo)

# --- KPR role priors (per-round kills; addendum, pinned) ---------------------
# A player's shrunk KPR regresses toward one of these; an unknown role (the
# common case -- the data layer rarely tags role) falls back to NEUTRAL_KPR.
KPR_PRIORS = {"rifler": 0.68, "awp": 0.63, "igl": 0.60}
NEUTRAL_KPR = 0.679   # HLTV published average KPR (addendum) -- unknown-role fallback

# --- headshot-share role priors (fraction of kills that are headshots) -------
# The AWP flag is the single biggest hs_share discriminator (AWP kills are body
# shots); riflers/IGLs frag with rifles and headshot far more. IGL reuses the
# rifler value (see module docstring).
HS_PRIORS = {"rifler": 0.49, "awp": 0.33, "igl": 0.49}
NEUTRAL_HS = 0.47   # ~4:1 rifler:AWP pooled average -- unknown-role fallback

# --- shrinkage strengths -----------------------------------------------------
# KPR is shrunk in ROUND-space (kills scale with rounds, so the effective sample
# is weighted rounds, not maps). Band 150-250 rounds; AWP at the high end.
K_KPR = {"rifler": 150.0, "awp": 250.0, "igl": 150.0}
NEUTRAL_K_KPR = 200.0   # unknown-role fallback (mid-band)
# hs_share is a persistent per-player rate shrunk in KILL-space (beta-binomial
# strength ~200-400 kills; midpoint).
HS_STRENGTH = 300.0

# --- within-player win-probability tilt --------------------------------------
# KPR_adj = KPR_base * (1 + BETA_WIN*(W_map - 0.5)): the winning side frags MORE
# per round (won skirmishes, better economy). This is a SEPARATE effect from the
# round count: E[Rounds] already FALLS for lopsided maps (blowouts = fewer
# rounds), so for total kills the rising KPR and falling E[R] partially offset --
# being a big favorite is roughly kill-NEUTRAL for the mean (it mainly cuts
# variance). Do NOT double-count rounds into this tilt.
BETA_WIN = 0.20

# --- Kills (Maps 1-2) map-to-map correlation (JUDGMENT CALL, calibratable) ---
RHO = 0.15

# --- clamps (sane bounds; JUDGMENT CALLS, documented) ------------------------
P_WIN_CLAMP = (0.01, 0.99)     # a supplied/devigged map win prob off the extremes
KPR_CLAMP = (0.30, 1.20)       # a shrunk per-round kill rate kept sane
HS_SHARE_CLAMP = (0.01, 0.99)  # a headshot fraction kept in the OPEN unit interval

# role label normalization: sources emit varied labels; map them to the internal
# 3-role keys. Unknown -> None (the projector then uses the NEUTRAL priors + a
# data_gap -- CS2 keeps the row, unlike LoL which drops an unknown-role row).
_ROLE_ALIASES = {
    "awper": "awp", "awp'er": "awp", "sniper": "awp", "sniper role": "awp",
    "primary awp": "awp", "awp player": "awp",
    "in-game leader": "igl", "ingame leader": "igl", "in game leader": "igl",
    "leader": "igl", "caller": "igl",
    "rifle": "rifler", "rifles": "rifler", "entry": "rifler",
    "entry fragger": "rifler", "entry-fragger": "rifler", "entryfragger": "rifler",
    "lurker": "rifler", "support": "rifler", "spacetaker": "rifler",
    "star": "rifler", "rifler role": "rifler",
}


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def clamp_p(p):
    return _clamp(p, *P_WIN_CLAMP)


def clamp_kpr(k):
    return _clamp(k, *KPR_CLAMP)


def clamp_hs_share(s):
    return _clamp(s, *HS_SHARE_CLAMP)


def normalize_role(role):
    """A raw role label -> one of {rifler, awp, igl}, or None when it maps to no
    known role. Unlike LoL, None is NOT a drop signal -- the projector treats an
    unknown role as "use the NEUTRAL prior + flag a data_gap"."""
    if role is None:
        return None
    r = str(role).strip().lower()
    r = _ROLE_ALIASES.get(r, r)
    return r if r in KPR_PRIORS else None


def kpr_prior(role):
    """The role's per-round KPR prior; NEUTRAL_KPR for an unknown/None role."""
    return KPR_PRIORS[role] if role in KPR_PRIORS else NEUTRAL_KPR


def hs_prior(role):
    """The role's headshot-share prior; NEUTRAL_HS for an unknown/None role."""
    return HS_PRIORS[role] if role in HS_PRIORS else NEUTRAL_HS


def k_kpr(role):
    """The role's KPR shrinkage pseudo-count (rounds); NEUTRAL_K_KPR when
    unknown. AWP is shrunk harder (higher K) -- more volatile per-round output."""
    return K_KPR[role] if role in K_KPR else NEUTRAL_K_KPR


def shrink_kpr(obs, r_obs, prior, k):
    """Player KPR regressed toward its role prior in ROUND-space:
    (obs*R_obs + prior*K)/(R_obs + K). `R_obs` is the player's weighted round
    sample (NOT map count) -- kills scale with rounds, so the effective sample
    is rounds. Zero/absent rounds -> the prior."""
    return shrink(obs, r_obs or 0, prior, k)


def shrink_hs(obs, kills_obs, prior, strength):
    """Player headshot-share regressed toward its role prior in KILL-space
    (beta-binomial): (obs*kills + prior*strength)/(kills + strength). Zero/absent
    kills -> the prior."""
    return shrink(obs, kills_obs or 0, prior, strength)


def kpr_adj(kpr_base, w_map):
    """Within-player win-probability tilt: KPR_base*(1 + BETA_WIN*(w_map - 0.5)).
    Raises KPR above the baseline for a favorite (w_map>0.5), lowers it for an
    underdog, and is a fixed point at an even map (w_map=0.5). This is the
    winning-side-frags-more-per-round effect ONLY; the round count is handled
    separately by cs2_rounds.expected_rounds (see BETA_WIN's docstring on why
    the two partially offset for total kills)."""
    return kpr_base * (1.0 + BETA_WIN * (w_map - 0.5))


def combine_dispersion(mu1, mu2, c_map, rho):
    """Analytic-NB two-map dispersion combine for Kills (Maps 1-2) -- IDENTICAL
    math to lol_context.combine_dispersion. Each map has Var_i = c_map^2*mu_i;
    the correlated sum has Var_sum = Var1 + Var2 + 2*rho*sqrt(Var1*Var2), and the
    effective dispersion on the summed mean is c_sum = sqrt(Var_sum / mu_sum).
    For rho>0, c_sum > c_map (positive map-to-map correlation widens the tail
    beyond a naive independent sum). Returns c_map when mu_sum <= 0."""
    mu_sum = mu1 + mu2
    if mu_sum <= 0:
        return c_map
    var1 = c_map * c_map * mu1
    var2 = c_map * c_map * mu2
    var_sum = var1 + var2 + 2.0 * rho * math.sqrt(var1 * var2)
    return math.sqrt(var_sum / mu_sum)


def compound_hs(mu_kills, c_kills, hs_share):
    """COMPOUND (over-dispersed) headshot moments via the law of total variance
    (research: CS2 headshot section). Headshots = kills thinned by hs_share,
    where kills is itself OVER-dispersed, so HS is over-dispersed too (never the
    under-dispersed Binomial the LoL assists path uses):

        E[HS]   = mu_kills * hs_share
        Var(HS) = hs_share^2 * Var(kills) + mu_kills * hs_share * (1 - hs_share)
        Var(kills) = c_kills^2 * mu_kills

    The first Var(HS) term is the inherited (over-dispersed) kills variance
    scaled by the thinning; the second is the binomial-thinning variance.
    Returns (E[HS], c_HS) where c_HS = sqrt(Var(HS)/E[HS]) > 1 -- fed straight
    into count.prob_over (Poisson/NB), NOT edge.projection.binom. Returns
    (0.0, 1.0) for a degenerate zero mean."""
    e_hs = mu_kills * hs_share
    if e_hs <= 0:
        return 0.0, 1.0
    var_kills = c_kills * c_kills * mu_kills
    var_hs = hs_share * hs_share * var_kills + mu_kills * hs_share * (1.0 - hs_share)
    return e_hs, math.sqrt(var_hs / e_hs)
