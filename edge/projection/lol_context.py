"""LoL league constants, small-sample shrinkage, and clamped share/environment
helpers (spec 2026-07-14 §4.3 + §9). Mirrors edge/projection/wnba_context.py's
discipline: every share/rate is shrunk toward a league prior by sample size and
clamped so a noisy small sample can't swing a projection wildly, and a missing
input fails soft to a neutral value (the projector, not this module, appends the
`data_gaps` string).

ALL numeric constants below are the researcher's v1 values, marked PROVISIONAL
in the spec (unreplicated split-half computations -- direction credible, decimals
provisional). They are shrinkage targets / priors, recomputed from data when the
historical pull lands (spec §5 gate). Two scalars the spec does NOT pin are
documented JUDGMENT CALLS: K_TEAM (team KPW/KPL shrink pseudo-count) and reusing
the kill-share per-role K for assist-share shrinkage.
"""
import math

from edge.projection.context import shrink   # (obs*n + prior*pseudo)/(n+pseudo)

# --- league per-map kill environment (spec §4.3, PROVISIONAL) ----------------
# KPW/KPL are per-MAP kills in WON / LOST maps (ratio ~2.04). A team's own
# KPW/KPL are shrunk toward these; a team with too few maps falls back to them.
KPW = 22.2
KPL = 10.9
# assists-per-kill ratio (team assists = A/K * team kills), PROVISIONAL.
AK = 2.14

# --- 2026 role priors (PROVISIONAL) ------------------------------------------
# Kill share of a team's map kills, by role.
ROLE_PRIORS_KILL = {"bot": 0.286, "mid": 0.246, "jng": 0.231, "top": 0.182, "sup": 0.055}
# Assist share of a team's map assists, by role.
ROLE_PRIORS_ASSIST = {"sup": 0.312, "jng": 0.218, "mid": 0.171, "bot": 0.159, "top": 0.140}

# --- per-role share shrinkage pseudo-counts (units: maps; spec §4.3) ---------
# Kill-share reliabilities top .68/bot .66/jng .64/mid .60/sup .47 -> these K.
K_KSHARE = {"top": 29, "bot": 29, "jng": 32, "mid": 38, "sup": 66}
# JUDGMENT CALL: the spec pins per-role K only for KILL-share. Assist-share is
# shrunk toward its own prior with the SAME per-role K (the reliability constant
# is a "how many maps to trust this player's share" quantity that is per-role;
# absent an assist-specific reliability study, reusing it is the defensible v1
# choice). Recompute an assist-specific K from the first pull if it diverges.
K_ASHARE = dict(K_KSHARE)

# --- team KPW/KPL shrinkage pseudo-count (JUDGMENT CALL) ----------------------
# The spec fixes the rolling window (~10-15 maps, exp half-life ~8) but not the
# shrink-toward-league pseudo-count. 10 sits in that band: a team is ~half-
# regressed to the league constant at ~10 sampled maps, fully at 0. Documented
# v1 choice pending the first pull's calibration.
K_TEAM = 10.0

# --- Kills (Maps 1-2) map-to-map correlation (spec §4.3, calibratable) -------
# rho for the analytic-NB two-map variance combine. Default 0.28; the two
# research docs give 0.264 vs 0.324, so the real value is fit from data in the
# calibrated range 0.26-0.32 (do NOT hard-pick outside it).
RHO = 0.28

# --- clamps (sane bounds; JUDGMENT CALLS, documented) ------------------------
# A supplied per-map price (or devigged map_p) kept off the degenerate extremes.
P_WIN_CLAMP = (0.01, 0.99)
# A role's kill/assist share of its team -- floored at 0 (Binomial p validity)
# and capped at a sane 0.6 (no single role realistically owns >60% of a team's
# map kills/assists; caps a runaway small-sample obs).
SHARE_CLAMP = (0.0, 0.60)
# A team's per-map kills in won/lost maps -- bounded to a sane [1, 40] so a
# corrupt/degenerate input can't produce a nonsense environment.
TEAM_RATE_CLAMP = (1.0, 40.0)

# role label normalization: sources emit varied labels (ADC/Support/Jungle/...);
# map them to the internal 5-role keys. Unknown -> None (not projectable).
_ROLE_ALIASES = {
    "adc": "bot", "bottom": "bot", "bot lane": "bot", "botlane": "bot",
    "marksman": "bot", "ad carry": "bot",
    "support": "sup", "supp": "sup",
    "jungle": "jng", "jg": "jng", "jgl": "jng",
    "middle": "mid", "mid lane": "mid", "midlane": "mid",
    "top lane": "top", "toplane": "top",
}


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def clamp_p(p):
    return _clamp(p, *P_WIN_CLAMP)


def clamp_share(s):
    return _clamp(s, *SHARE_CLAMP)


def clamp_team_rate(r):
    return _clamp(r, *TEAM_RATE_CLAMP)


def normalize_role(role):
    """A raw role label -> one of {top, jng, mid, bot, sup}, or None when it maps
    to no known role (the projector treats that as not-numerically-projectable,
    since no share prior can be selected)."""
    if role is None:
        return None
    r = str(role).strip().lower()
    r = _ROLE_ALIASES.get(r, r)
    return r if r in ROLE_PRIORS_KILL else None


def kshare_bot(tk):
    """State-dependent BOT kill-share prior: min(.30, .26 + .004*max(tk-10,0))
    (spec §4.3). In higher-kill games the bot laner owns a larger slice; caps at
    .30 (reached at tk==20)."""
    return min(0.30, 0.26 + 0.004 * max(tk - 10.0, 0.0))


def kshare_jng(tk):
    """State-dependent JUNGLE kill-share prior, the mirror of kshare_bot: falls
    .248 -> .224 across tk 10..20 (spec §4.3: "jungle correspondingly .248->.224"),
    slope -.0024/kill, floored at .224."""
    return max(0.224, 0.248 - 0.0024 * max(tk - 10.0, 0.0))


def kill_share_prior(role, team_kills_est=None):
    """The role's kill-share prior. When a per-map team-kills estimate is
    available (spec §4.3: "apply only when a team-kills estimate is available"),
    bot/jungle use the STATE-DEPENDENT priors above (which replace the flat 2026
    values for those two roles); every other role, and the no-estimate case, uses
    the flat 2026 prior."""
    if team_kills_est is not None:
        if role == "bot":
            return kshare_bot(team_kills_est)
        if role == "jng":
            return kshare_jng(team_kills_est)
    return ROLE_PRIORS_KILL[role]


def assist_share_prior(role):
    """The role's flat 2026 assist-share prior (no documented state-dependence)."""
    return ROLE_PRIORS_ASSIST[role]


def shrink_share(obs, n, prior, k):
    """Player share (kill or assist) regressed toward its role prior by map
    sample size: (obs*n + prior*k)/(n+k). Zero/absent maps -> the prior (spec
    §4.3, "use kill-SHARE ... never raw kills")."""
    return shrink(obs, n or 0, prior, k)


def shrink_team_rate(obs, n, prior):
    """Team KPW/KPL regressed toward the league constant by map sample size with
    the K_TEAM pseudo-count. Zero/absent maps -> the league constant."""
    return shrink(obs, n or 0, prior, K_TEAM)


def team_kill_env(p_win_map, team_kpw, team_kpl):
    """TeamKillEnv = p_win_map*team_KPW + (1-p_win_map)*team_KPL (spec §4.3 /
    MAJOR 6: the REPLACE formulation). A convex blend of the team's own per-map
    won/lost kill rates -- NOT scaled by any per-minute CKPM (that would double-
    apply the win/loss split and reintroduce map length, both explicitly
    rejected)."""
    return p_win_map * team_kpw + (1.0 - p_win_map) * team_kpl


def combine_dispersion(mu1, mu2, c_map, rho):
    """Analytic-NB two-map dispersion combine for Kills (Maps 1-2) (spec §4.3 /
    MAJOR 7). Each map has Var_i = (c_map*sqrt(mu_i))^2 = c_map^2 * mu_i; the
    correlated sum has Var_sum = Var1 + Var2 + 2*rho*sqrt(Var1*Var2), and the
    effective dispersion on the summed mean is c_sum = sqrt(Var_sum / mu_sum).
    For rho>0, c_sum > c_map (the positive map-to-map correlation widens the
    tail beyond a naive independent sum). Returns c_map when mu_sum <= 0."""
    mu_sum = mu1 + mu2
    if mu_sum <= 0:
        return c_map
    var1 = c_map * c_map * mu1
    var2 = c_map * c_map * mu2
    var_sum = var1 + var2 + 2.0 * rho * math.sqrt(var1 * var2)
    return math.sqrt(var_sum / mu_sum)
