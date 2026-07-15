"""Tennis model-core constants + pure helpers (T3, spec §5) -- the tennis
analogue of `edge/projection/lol_context.py` / `wnba_context.py`: every
per-player rate is shrunk toward a TOUR prior by sample size and clamped, a
missing input fails soft to the prior, and the projector (not this module)
appends the `data_gaps` string.

ATP and WTA are kept STRICTLY SEPARATE (spec §5.2 / GATE #3): never borrow a WTA
parameter from ATP. All numeric priors below are PROVISIONAL tour averages,
recomputed per tour/surface from the Sackmann mirror on the first live pull
(spec §5.2 / GATE #5) -- direction credible, decimals provisional. They are
shrinkage targets, not fitted values.

The four pieces the model core needs (spec §5.1):
  1. Efron-Morris (James-Stein) small-sample shrinkage of a player's observed
     serve/return/ace/df rate toward the tour prior (`shrink_rate`, reusing
     `context.shrink`'s pseudo-count form -- the practical James-Stein shrink,
     mandatory for qualifiers / small samples).
  2. Barnett-Clarke opponent combine (`barnett_clarke_serve`): a player's
     serve-point-win vs THIS opponent = f_tour + (f_i - f_avg) - (g_j - g_avg)
     (own serve strength minus the opponent's return strength, relative to the
     tour), clamped into a sane band.
  3. Surface weighting (`surface_ace_mult`): ATP ace rates scaled by surface
     (clay down, grass/fast up, hard neutral); WTA left NEUTRAL (=1.0) in v1
     (spec §5.2 / GATE #6 -- the surface-speed report is ATP-only). No
     hand-coded indoor bonus (refuted).
  4. Elo-anchor re-centering (`anchor_recenter`, the subtle bit, spec §5.1/M2):
     blend the Barnett-Clarke implied match-win with the offline-mirror Elo
     anchor in LOGIT space, then re-center the two serve-point-wins by a common
     logit shift delta so the recomputed match-win equals that blended target.
     This is what stops the un-anchored point model from mispricing lopsided
     matches (point models are the worst raw match-outcome predictors,
     Kovalchik 2016). With no Elo anchor the caller emits a data_gap and GATE #7
     withholds live pricing (T5); T3 just surfaces the flag.
"""
import math

from edge.projection.context import shrink   # (obs*n + prior*pseudo)/(n+pseudo)
from edge.projection.tennis_markov import (match_win_prob, match_win_prob_mixed,
                                           set_win_prob)

_EPS = 1e-9

# --- per-tour provisional priors (spec §5.2, PROVISIONAL -- GATE #5) ----------
# serve = serve-point-win %, return = return-point-win % (= 1 - serve at the
# tour level: a served point is won by server or returner), ace/df = per-service-
# point ace / double-fault rate. ATP and WTA NEVER pooled (GATE #3).
TOUR_PRIORS = {
    "atp": {"serve": 0.64, "return": 0.36, "ace": 0.075, "df": 0.03},
    "wta": {"serve": 0.57, "return": 0.43, "ace": 0.035, "df": 0.05},
}

# --- small-sample shrinkage pseudo-counts (units: MATCHES; PROVISIONAL) -------
# JUDGMENT CALL: the spec mandates Efron-Morris/James-Stein shrinkage toward the
# tour prior but does not pin the pseudo-count. We use the practical pseudo-count
# form (context.shrink): serve/return point-win aggregate many points per match
# so they stabilize fast (K_SERVE small); ace/df are noisier per match, so we
# shrink them a touch harder (K_ACE larger). A 2-match qualifier sample is pulled
# strongly toward the prior; a 40-match sample toward the observation. Recompute
# an empirical-Bayes K from the first mirror pull if it diverges (GATE #5).
K_SERVE = 8.0
K_ACE = 10.0

# --- ATP surface ace multipliers (spec §5.2) ---------------------------------
# Aces swing ~2-3x by surface (fast grass/hard up, clay down). Hard = 1.0 anchor;
# indoor hard is treated as hard (NO hand-coded indoor bonus -- refuted, spec
# §5.2). Carpet (rare, fast) rides the grass value. Unknown surface -> 1.0.
# WTA is NEUTRAL (=1.0) in v1 -- the surface-speed report is ATP-only (GATE #6);
# a WTA multiplier is added only when a mirror-derived value is supplied.
ATP_SURFACE_ACE_MULT = {"clay": 0.80, "grass": 1.25, "hard": 1.0, "carpet": 1.25}

# --- clamps (sane bounds; JUDGMENT CALLS, documented) ------------------------
# Barnett-Clarke serve-point-win band: no realistic ATP/WTA server wins < 35% or
# > 85% of service points; caps a runaway combine. NOTE: this band clamps the
# RAW combine only -- the Elo-anchor re-centering (anchor_recenter) is a
# deliberate market override and is allowed the full (0,1) range (clamped only
# off the degenerate {0,1} extremes), so a genuine lopsided favorite can be
# priced correctly (the case the anchor exists for, spec §5.1).
SERVE_BAND = (0.35, 0.85)
ACE_BAND = (0.0, 0.30)     # per-service-point ace rate
DF_BAND = (0.0, 0.25)      # per-service-point double-fault rate
PROB_BAND = (0.01, 0.99)   # match-win / Elo probabilities off the degenerate ends

# --- variance classes (spec §9: games/sets stable, serve stats volatile) -----
# T3 owns this map locally so `project` returns the correct bucket without
# depending on an `intake.VARIANCE['tennis']` entry (that wiring is T5, §7 item
# 3, and this module must not touch intake). games/sets are the same-day-graded
# stable core; the serve-stat family (aces/DFs/break points) is volatile.
VARIANCE_CLASS = {
    "Total Games": "stable", "Games Won": "stable",
    "Total Sets": "stable", "Sets Won": "stable",
    "Aces": "volatile", "Double Faults": "volatile",
    "Break Points Won": "volatile",
}


def _clamp(x, lo, hi):
    return max(lo, min(hi, x))


def clamp_serve(p):
    return _clamp(p, *SERVE_BAND)


def clamp_ace(r):
    return _clamp(r, *ACE_BAND)


def clamp_df(r):
    return _clamp(r, *DF_BAND)


def clamp_prob(p):
    return _clamp(p, *PROB_BAND)


def normalize_tour(tour):
    """Normalize a tour label to 'atp' or 'wta'; anything unknown/absent -> 'atp'
    (ATP first in v1, spec §9). WTA is priced with WTA params only when the
    caller explicitly passes tour='wta'."""
    t = str(tour or "").strip().lower()
    return "wta" if t == "wta" else "atp"


def priors_for(tour):
    """The provisional prior bundle for `tour` (ATP/WTA kept separate)."""
    return TOUR_PRIORS[normalize_tour(tour)]


def shrink_rate(obs, n, prior, k):
    """Efron-Morris / James-Stein small-sample shrink of an observed per-player
    rate toward its tour `prior` by match sample size `n` (pseudo-count `k`).
    A missing observation (None) or zero sample -> the prior (never fabricated).
    This is `context.shrink`'s (obs*n + prior*k)/(n+k) form -- the practical
    pseudo-count shrink; mandatory for qualifiers / small samples (spec §5.1)."""
    if obs is None:
        return prior
    return shrink(float(obs), n or 0, prior, k)


def barnett_clarke_serve(serve_self, return_opp, priors):
    """Barnett-Clarke opponent combine (spec §5.1): player A's serve-point-win
    vs THIS opponent B =

        f_ij = f_tour + (f_i - f_avg) - (g_j - g_avg)

    where f_i = A's (shrunk) serve-point-win, g_j = B's (shrunk) return-point-win,
    f_avg = f_tour = tour serve prior, g_avg = tour return prior. A's own serve
    strength (relative to tour) LIFTS the number; the opponent's return strength
    (relative to tour) LOWERS it. Returned UNCLAMPED -- callers apply
    `clamp_serve` (the raw-combine band)."""
    return (priors["serve"]
            + (serve_self - priors["serve"])
            - (return_opp - priors["return"]))


def surface_ace_mult(surface, tour):
    """ATP ace-rate surface multiplier (spec §5.2): clay ~0.80, grass/carpet
    ~1.25, hard 1.0 (indoor hard == hard, no indoor bonus). Unknown/absent
    surface -> 1.0. WTA is NEUTRAL (=1.0) in v1 -- ATP-only surface-speed report
    (GATE #6).

    APPLIED TO THE TOUR PRIOR ONLY (audit fix): the observed ace rate comes from
    a surface-gated rolling window (spec §5.2 mandates surface-gated recency),
    so the observation ALREADY carries the surface effect -- multiplying the
    whole shrunk rate double-applied it (~14% systematic clay under-pricing for
    data-rich players, mirror-image on grass). The coherent estimate shrinks the
    on-surface observation toward `prior * mult` (the tour-wide prior mapped
    onto this surface), which is what `build_match_sim` now does. Serve-point-
    win's surface dependence is likewise carried by the gated window and is not
    scaled at all."""
    if normalize_tour(tour) != "atp":
        return 1.0
    if not surface:
        return 1.0
    return ATP_SURFACE_ACE_MULT.get(str(surface).strip().lower(), 1.0)


def variance_for(prop_type):
    """The volatility bucket for a canonical tennis prop_type (games/sets
    'stable', serve stats 'volatile'); anything unlisted -> 'medium'."""
    return VARIANCE_CLASS.get(prop_type, "medium")


# ---------------------------------------------------------------------------
# Elo-anchor re-centering (spec §5.1 / M2 -- the subtle bit)
# ---------------------------------------------------------------------------


def _logit(p):
    p = clamp_prob(p)
    return math.log(p / (1.0 - p))


def _sigmoid(x):
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def implied_match_win(pA_serve, pB_serve, best_of, super_tiebreak_final=False):
    """Closed-form P(A wins the match) from the two serve-point-wins, via the
    pure engine (set_win_prob -> Bo3/Bo5 match polynomial). The cheap match-win
    the anchor targets.

    `super_tiebreak_final` MUST match the flag handed to
    `tennis_sim.simulate_match` (audit fix): a slam deciding set is a full set
    whose 6-6 TB is to 10 points, so the deciding set's win prob differs from a
    regular set's and the match polynomial mixes the two
    (`match_win_prob_mixed`). Solving the anchor against the regular-set form
    while the sim prices the super-TB form left the anchored match-win points
    off its target exactly in the lopsided matches the anchor exists for."""
    s = set_win_prob(pA_serve, pB_serve)
    if super_tiebreak_final:
        s_dec = set_win_prob(pA_serve, pB_serve, super_tiebreak=True)
        return match_win_prob_mixed(s, s_dec, best_of)
    return match_win_prob(s, best_of)


def anchor_recenter(pA_serve, pB_serve, best_of, p_elo, w_e=0.5, w_bc=0.5,
                    super_tiebreak_final=False):
    """Re-center the two Barnett-Clarke serve-point-wins onto the Elo anchor
    (spec §5.1 / M2). Returns (pA_new, pB_new, p_bc, p_target, delta):

      * p_bc     = the Barnett-Clarke implied match-win (`implied_match_win`).
      * p_target = the LOGIT-space blend of the Elo anchor and p_bc:
            logit(p_target) = w_e*logit(p_elo) + w_bc*logit(p_bc)
        v1 weights w_e = w_bc = 0.5 (documented + calibratable; the recon notes
        an adaptive-by-rank-tier w_e as a future refinement).
      * delta    = the common logit shift solved (monotone bisection) so that
        match_win(sigmoid(logit(pA)+delta), sigmoid(logit(pB)-delta)) == p_target
        -- A's serve lifted and B's lowered symmetrically in logit space. The
        recomputed match-win is monotone increasing in delta, so a bracketed
        bisection converges to the unique shift.
      * pA_new, pB_new = the re-centered serve-point-wins (clamped only off the
        degenerate {0,1} ends -- NOT the [0.35,0.85] raw-combine band, so a
        genuine lopsided favorite is reproduced; that is the case the anchor
        exists for).

    Point models alone are the worst raw match-outcome predictors (Kovalchik
    2016); this anchoring is what fixes lopsided favorite-vs-qualifier pricing.
    `super_tiebreak_final` must match the sim's flag so the solved delta hits
    the target under the SAME deciding-set treatment the sim prices (audit fix).
    """
    p_bc = implied_match_win(pA_serve, pB_serve, best_of, super_tiebreak_final)
    logit_target = w_e * _logit(p_elo) + w_bc * _logit(p_bc)
    p_target = _sigmoid(logit_target)

    la = _logit(pA_serve)
    lb = _logit(pB_serve)

    def match_win_at(delta):
        pa = _sigmoid(la + delta)
        pb = _sigmoid(lb - delta)
        return implied_match_win(pa, pb, best_of, super_tiebreak_final)

    # match_win_at is strictly increasing in delta; [-6, 6] logit units spans
    # essentially (0, 1), so the bracket contains the target for any realistic
    # p_target. ~60 bisection steps -> shift resolved to ~1e-14.
    lo, hi = -6.0, 6.0
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if match_win_at(mid) < p_target:
            lo = mid
        else:
            hi = mid
    delta = 0.5 * (lo + hi)

    pA_new = _clamp(_sigmoid(la + delta), _EPS, 1.0 - _EPS)
    pB_new = _clamp(_sigmoid(lb - delta), _EPS, 1.0 - _EPS)
    return pA_new, pB_new, p_bc, p_target, delta
