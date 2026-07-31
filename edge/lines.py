"""Line-gap translation: price a DFS prop whose line NO book prices exactly by
projecting the two-sided consensus at the book's OTHER lines through a fitted
distribution. This is the ONE modeled step in Feed 2 — everywhere else the
market's own devigged price is the answer; here we translate that price across a
line gap (DFS 20.5 while every book prices 25.5 is a real Over edge, not noise).

Pure math, no scipy (not in requirements.txt): normal CDF via math.erf, inverse
normal via Acklam's rational approximation. Callers (edge.ev.ev_rows) flag every
translated row line_gap=True so the dashboard holds it to a higher edge bar.
"""
import math

SIGMA_FLOOR = 0.5   # noisy two-line consensus can imply an implausibly tight sd
DEFAULT_DISPERSION = 1.0   # counting stats default to Poisson-ish sd ~ sqrt(mu)

# --- discrepancy zone (wide line-gap translation) -----------------------------
# The trusted far-line gate below is denominated in LINE units (2.5 pts, or 35% of
# the level). That is right for low-count MLB props but WRONG for high-variance
# stats: a 1.5-sigma WNBA points / tennis games move is 6-15 pts, so the line-unit
# gate silently DROPS exactly the big DFS-vs-book discrepancies the board exists to
# surface (they fell through as no-edge "informational" rows). Past the trusted
# gate we now still translate, but shrink the result toward the 0.5 breakeven so an
# uncalibrated or far extrapolation can never fabricate a confident edge, and we
# flag the row so the dashboard holds it to its own (higher) bar. A hard sigma cap
# past the trusted gate keeps a genuinely unpriceable extrapolation returning None.
Z_SOFT = 1.0               # <= this many sigmas past the gate: only the prior-quality haircut
Z_DISCREPANCY_CAP = 3.0    # > this many sigmas past the nearest priced line: unpriceable (None)
PRIOR_QUALITY_PRIOR = 0.7  # a documented-but-uncalibrated prior earns partial confidence
PRIOR_QUALITY_BARE = 0.5   # a bare DEFAULT_DISPERSION fallback earns the least

# (league -> prop_types) whose dispersion c is FITTED from realized data (docs/
# calibration), not a conservative prior. Only these earn FULL confidence in the
# wide-gap discrepancy zone; everything else is shrunk harder. Mirror DISPERSION's
# calibration status — extend when a league passes its calibration gate.
CALIBRATED = {"mlb": {"Total Bases", "Hits+Runs+RBIs", "Hits", "Singles"}}

# League-scoped overdispersion c in the one-point Normal sd = c*sqrt(mu):
# {league: {prop_type: c}}. MLB values are FITTED (docs/calibration/
# dispersion-2026-07-11: trusted n, 90% CI excludes the old prior, cross-line
# log-loss improves); the rest are conservative priors awaiting their calibration
# gates (WNBA archives began 2026-07-11; tennis has no stat feed). Singles is
# sub-Poisson — the count path floors it to Poisson (c <= 1), it tightens only the
# Normal path. Larger c widens the projected tail.
#
# The league dimension mirrors intake.VARIANCE / calib.REALIZED and closes a
# cross-league collision: LoL and CS2 BOTH use the canonical "Kills (Maps 1-2)" /
# "Kills (Map 1)" strings, so a flat {prop_type: c} would let CS2 silently read
# LoL's fitted c (and the weekly calibrator would pool both leagues' realized
# variance into one c). Read via dispersion_c(prop_type, league) — never index
# DISPERSION[prop_type] directly.
DISPERSION = {
    "mlb": {
        "Total Bases": 1.376,
        "Hits+Runs+RBIs": 1.412,
        "Hits": 1.102,
        "Singles": 0.83,
    },
    # WNBA: Points/Pts+Asts/Pts+Rebs are FITTED from realized data (docs/calibration/
    # dispersion-2026-07-19, reconfirmed dispersion-2026-07-20: trusted n, 90% CI
    # excludes the prior, cross-line log-loss improves). Rebounds/Assists/
    # 3-Pointers Made/Pts+Rebs+Asts stay HELD at conservative priors -- the
    # 2026-07-20 report re-fit all four against a wider window and NONE clear all
    # three gates yet:
    #   Pts+Rebs+Asts 1.505 (n=278): CI 1.388-1.615 still covers the 1.45 prior,
    #     and cross-line log-loss is exactly tied (0.6846 prior vs 0.6846 fitted).
    #   Rebounds 1.087 (n=254): CI 1.008-1.169 still covers the 1.15 prior, AND
    #     validation is worse (0.6559 -> 0.6567).
    #   Assists 1.058 (n=189): CI 0.968-1.142 now excludes the 1.25 prior, but
    #     validation is worse (0.6888 -> 0.6964) -- held on that gate alone.
    #   3-Pointers Made 1.077 (n=177): CI 0.97-1.189 now excludes the 1.20 prior,
    #     but validation is worse (0.7155 -> 0.7348) -- held on that gate alone.
    #   Rebs+Asts 0.99 (n=136): still PROVISIONAL, n < 150.
    # Re-run this gate check against each new weekly report rather than promoting
    # by n or "trusted" status alone. Projector reads these as its NB dispersion c
    # (Points/PRA highest-confidence).
    "wnba": {
        "Points": 1.683,
        "Pts+Asts": 1.627,
        "Pts+Rebs": 1.611,
        "Pts+Rebs+Asts": 1.45,
        "Rebounds": 1.15,
        "Assists": 1.25,
        "3-Pointers Made": 1.20,
    },
    # LoL Kills conservative near-Poisson priors (spec 2026-07-14 §4.3/§5 HARD
    # GATE): map kills ship near-Poisson, NOT the research's heteroscedastic
    # vm(mu) formula (unreplicated, gated until an independent held-out split).
    # "Kills (Map 1)" is the single-map prop's c; "Kills (Maps 1-2)" is the
    # PER-MAP c the analytic-NB two-map combine widens by the correlation rho
    # into c_sum (see edge/projection/lol_context.combine_dispersion) -- a
    # separate key so the two prop types calibrate independently.
    "lol": {
        "Kills (Map 1)": 1.10,
        "Kills (Maps 1-2)": 1.10,
    },
    # CS2 kills are mildly OVER-dispersed round-conditioned (research addendum
    # CS2 section: expect dispersion RICHER than MLB Total Bases 1.376, band
    # c~1.35-1.4) -- 1.40 is the documented v1 prior, calibratable via
    # edge/calib.py once realized CS2 props accrue. "Kills (Map 1)" is the
    # single-map prop's c; "Kills (Maps 1-2)" is the PER-MAP c the analytic-NB
    # two-map combine widens by the correlation rho into c_sum (see
    # edge/projection/cs2_context.combine_dispersion). "Headshots (Maps 1-2)" is
    # a documented PLACEHOLDER for the calib pipeline ONLY -- the projector does
    # NOT read it; headshot c_HS is computed analytically per-row (law of total
    # variance, over-dispersed) in cs2_context.compound_hs. Present so the
    # calibrator doesn't fall an over-dispersed stat to DEFAULT_DISPERSION 1.0.
    "cs2": {
        "Kills (Map 1)": 1.40,
        "Kills (Maps 1-2)": 1.40,
        "Headshots (Maps 1-2)": 1.40,
    },
    # Tennis prior (no stat feed yet; conservative until a calibration gate opens).
    "tennis": {
        "Total Games": 1.15,
    },
}


def dispersion_c(prop_type, league="mlb"):
    """Overdispersion c for `prop_type` within `league` (sd = c*sqrt(mu)). The
    `league` arg is back-compat-optional with the SAME shape as
    intake.variance_class: every existing MLB caller (no league arg) gets today's
    exact MLB values via the 'mlb' default. A league with no bucket — including an
    unregistered league like 'cs2' — or a prop_type absent from its bucket falls to
    DEFAULT_DISPERSION, so CS2's 'Kills (Maps 1-2)' can never read LoL's fitted c.
    League is normalized (strip + lowercase); prop_type keys keep their canonical
    casing ('Total Bases', 'Kills (Map 1)')."""
    bucket = DISPERSION.get(str(league).strip().lower(), {})
    return bucket.get(prop_type, DEFAULT_DISPERSION)


def _resolve_c(prop_type, league):
    """Dispersion c for translate_p_over. An explicit `league` -> dispersion_c
    (league-scoped). `league is None` (a positional/pre-scope call) -> search every
    bucket for the prop_type, reproducing the old flat {prop_type: c} lookup so
    existing callers are byte-identical. Reads the module-global DISPERSION at call
    time, so calib.cross_line_log_loss's monkeypatch still takes effect."""
    if prop_type is None:
        return DEFAULT_DISPERSION
    if league is not None:
        return dispersion_c(prop_type, league)
    for bucket in DISPERSION.values():
        if prop_type in bucket:
            return bucket[prop_type]
    return DEFAULT_DISPERSION


def _prior_quality(prop_type, league):
    """Confidence multiplier in [0, 1] for a discrepancy-zone translation: 1.0 when
    (league, prop_type)'s dispersion c is FITTED (CALIBRATED), PRIOR_QUALITY_PRIOR for
    a documented-but-uncalibrated prior (present in DISPERSION), PRIOR_QUALITY_BARE for
    a bare DEFAULT_DISPERSION fallback. `league is None` mirrors _resolve_c's any-bucket
    search so a pre-scope flat call still distinguishes a known prior from a bare one."""
    if prop_type is None:
        return PRIOR_QUALITY_BARE
    if league is not None:
        lg = str(league).strip().lower()
        if prop_type in CALIBRATED.get(lg, ()):
            return 1.0
        return (PRIOR_QUALITY_PRIOR if prop_type in DISPERSION.get(lg, {})
                else PRIOR_QUALITY_BARE)
    for bucket in DISPERSION.values():
        if prop_type in bucket:
            return PRIOR_QUALITY_PRIOR
    return PRIOR_QUALITY_BARE


def _shrink_keep(z, prop_type, league):
    """Fraction of the translated edge to KEEP in the discrepancy zone: the prior
    quality haircut times a linear ramp from 1.0 at Z_SOFT sigmas to 0.0 at
    Z_DISCREPANCY_CAP. p_out = 0.5 + (p - 0.5) * keep, so a wider gap or weaker prior
    pulls the price monotonically toward the 0.5 breakeven (never past it)."""
    ramp = (Z_DISCREPANCY_CAP - z) / (Z_DISCREPANCY_CAP - Z_SOFT)
    ramp = max(0.0, min(1.0, ramp))
    return _prior_quality(prop_type, league) * ramp


def phi(x):
    """Standard normal CDF via the error function."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


# Acklam's inverse-normal rational-approximation coefficients (abs error < 1.2e-9
# before refinement; one Halley step below drives it to machine precision).
_A = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
      1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
_B = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
      6.680131188771972e+01, -1.328068155288572e+01)
_C = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
      -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
_D = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
      3.754408661907416e+00)
_P_LOW = 0.02425
_P_HIGH = 1.0 - _P_LOW


def phi_inv(p):
    """Inverse standard normal CDF (quantile), Acklam's approximation + one Halley
    refinement. Defined on the open interval (0, 1)."""
    if not 0.0 < p < 1.0:
        raise ValueError("phi_inv defined on (0, 1)")
    if p < _P_LOW:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((_C[0]*q+_C[1])*q+_C[2])*q+_C[3])*q+_C[4])*q+_C[5]) / \
            ((((_D[0]*q+_D[1])*q+_D[2])*q+_D[3])*q+1.0)
    elif p <= _P_HIGH:
        q = p - 0.5
        r = q * q
        x = (((((_A[0]*r+_A[1])*r+_A[2])*r+_A[3])*r+_A[4])*r+_A[5])*q / \
            (((((_B[0]*r+_B[1])*r+_B[2])*r+_B[3])*r+_B[4])*r+1.0)
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((_C[0]*q+_C[1])*q+_C[2])*q+_C[3])*q+_C[4])*q+_C[5]) / \
            ((((_D[0]*q+_D[1])*q+_D[2])*q+_D[3])*q+1.0)
    # Halley step: refine against the true CDF (e is the residual, u its derivative).
    e = phi(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    return x - u / (1.0 + x * u / 2.0)


def _two_point_normal(used):
    """Two (line, p_over) points -> the exactly-fitted Normal (mu, sigma), or None when
    the two prices are identical (no scale info). Each point gives line = mu+sigma*phi_inv
    (1-p); two lines solve (mu, sigma). Caller VALIDATES sigma before trusting the fit —
    devig noise on two independently-priced lines can imply a wild (or inverted) scale."""
    (l0, p0), (l1, p1) = used
    z0, z1 = phi_inv(1.0 - p0), phi_inv(1.0 - p1)
    if abs(z0 - z1) < 1e-9:   # identical prices at two lines carry no scale info
        return None
    sigma = (l0 - l1) / (z0 - z1)
    mu = l0 - sigma * z0      # anchor mu on the nearer line (l0)
    return mu, sigma


def _one_point_normal(line, p, target, c):
    """One (line, p_over) point -> P(over) at target under a Poisson-dispersion Normal
    (sd = c*sqrt(mu)). With z = phi_inv(1-p) and s = sqrt(mu): line = mu + c*sqrt(mu)*z
    -> s^2 + c*z*s - line = 0 -> s = (-c*z + sqrt(c^2 z^2 + 4 line)) / 2."""
    z = phi_inv(1.0 - p)
    disc = c * c * z * z + 4.0 * line
    assert disc > 0, "discriminant must be positive for a positive line"
    s = (-c * z + math.sqrt(disc)) / 2.0
    assert s > 0, "sd root must be positive"   # guaranteed while line > 0
    mu = s * s
    sigma = c * s
    return 1.0 - phi((target - mu) / sigma)


def _poisson_survival(k, lam):
    """P(X > k) for X ~ Poisson(lam), integer threshold k. A half-integer line L has
    P(X > L) = P(X > floor(L)) since no integer sits in (floor(L), L]."""
    term = math.exp(-lam)   # pmf(0)
    cdf = term
    for i in range(1, k + 1):
        term *= lam / i
        cdf += term
    return 1.0 - cdf


def _poisson(src_line, src_p, target_line):
    """Pure-Poisson translation for low-count stats: infer lambda from the source
    survival by bisection (survival is monotone in lambda), re-evaluate at target."""
    k_src = int(math.floor(src_line))
    lo, hi = 0.0, 1.0
    while _poisson_survival(k_src, hi) < src_p:   # bracket lambda from above
        hi *= 2.0
        if hi > 1e6:
            return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if _poisson_survival(k_src, mid) < src_p:
            lo = mid
        else:
            hi = mid
    lam = 0.5 * (lo + hi)
    return _poisson_survival(int(math.floor(target_line)), lam)


def _nb_survival(k, mu, r):
    """P(X > k) for X ~ NegBinomial(mean mu, size r), integer k. Mirrors _poisson_survival:
    pmf(0) = (r/(r+mu))^r, pmf(i) = pmf(i-1) * ((r+i-1)/i) * (mu/(r+mu))."""
    ratio = mu / (r + mu)
    term = (r / (r + mu)) ** r   # pmf(0)
    cdf = term
    for i in range(1, k + 1):
        term *= (r + i - 1) / i * ratio
        cdf += term
    return 1.0 - cdf


def _count_survival(k, mu, c):
    """Unified P(X > k) for a count prop under dispersion c: pure Poisson at c == 1.0,
    negative binomial (size r = mu/(c^2-1), same parameterization as _neg_binomial) when
    c > 1.0. A thin dispatcher over the existing survival functions — the calibrator's
    count-path mu inversion inverts through this so it must track lines.py's own priors."""
    if c <= 1.0:
        return _poisson_survival(k, mu)
    return _nb_survival(k, mu, mu / (c * c - 1.0))


def _neg_binomial(src_line, src_p, target_line, c):
    """NB translation for CLUMPED low-count combo stats (one MLB HR adds 3+ to HRR at once):
    variance = c^2*mu, i.e. size r = mu/(c^2-1), so it carries the SAME per-prop dispersion
    as _one_point_normal. Poisson understates P(X>=2 | X>=1) here, inflating 'under'. Infer
    mu from the source survival by bisection (monotone in mu; r tracks mu), re-evaluate at
    target. Requires c > 1.0 (c == 1.0 is pure Poisson via _count_translate)."""
    denom = c * c - 1.0
    k_src = int(math.floor(src_line))
    def surv(k, mu):
        return _nb_survival(k, mu, mu / denom)
    lo, hi = 0.0, 1.0
    while surv(k_src, hi) < src_p:   # bracket mu from above
        hi *= 2.0
        if hi > 1e6:
            return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if surv(k_src, mid) < src_p:
            lo = mid
        else:
            hi = mid
    mu = 0.5 * (lo + hi)
    return surv(int(math.floor(target_line)), mu)


def _count_translate(src_line, src_p, target_line, c):
    """Low-count (source AND target < 2.0) count-distribution translation. c == 1.0 -> pure
    Poisson (unit-increment stats). c > 1.0 -> negative binomial (clumped combo stats)."""
    if c <= 1.0:
        p = _poisson(src_line, src_p, target_line)
        return None if p is None else (p, "poisson")
    p = _neg_binomial(src_line, src_p, target_line, c)
    return None if p is None else (p, "neg-binomial")


def _single_point(line, p, target, prop_type, league=None):
    """One priced (line, p_over) -> (p_over_at_target, method) | None. Shared by len(pts)==1
    and the two-point fallback. Guards: source price outside [0.05, 0.95] -> None. Line AND
    target both < 2.0 -> count distribution; else Poisson-dispersion Normal."""
    if not (0.05 <= p <= 0.95):
        return None
    c = _resolve_c(prop_type, league)
    if line < 2.0 and target < 2.0:
        return _count_translate(line, p, target, c)
    q = _one_point_normal(line, p, target, c)
    return None if q is None else (q, "one-point-normal")


def _translate_core(pts, target, nearest_line, nearest_p, prop_type, league):
    """The trusted translation body (two-point Normal, else single-point) -> (p, method)
    | None. Factored out so the trusted zone and the discrepancy zone share EXACTLY the
    same math — the discrepancy zone only shrinks the returned p afterwards.

    A two-point solve is TRUSTED only when it yields a plausible scale; a noisy or
    inverted fit falls back to the single-point translation from the nearest line
    (never a clamp — a clamped sigma is an ultra-confident fit built on contradictory
    devig prices). Fall back when the lines are too close to carry scale (< 1.0 apart),
    or sigma is inverted/too tight/wider than twice the prop's dispersion prior."""
    if len(pts) >= 2:
        used = sorted(pts, key=lambda lp: abs(lp[0] - target))[:2]
        (l0, _), (l1, _) = used
        if all(0.05 <= p <= 0.95 for _, p in used) and abs(l0 - l1) >= 1.0:
            solved = _two_point_normal(used)
            if solved is not None:
                mu, sigma = solved
                c = _resolve_c(prop_type, league)
                sigma_cap = 2.0 * c * math.sqrt(max(nearest_line, 1.0))
                if SIGMA_FLOOR <= sigma <= sigma_cap:
                    return 1.0 - phi((target - mu) / sigma), "two-point-normal"
    return _single_point(nearest_line, nearest_p, target, prop_type, league)


def translate_p_over(points, target_line, prop_type=None, league=None):
    """points = [(line, p_over), ...] from the TWO-SIDED consensus at a player+stat's
    other lines -> (p_over_at_target, method) | None. None means don't translate
    (caller falls back to today's unpriced informational row).

      * >= 2 distinct lines with a plausibly-scaled fit -> two-point Normal.
      * 1 line (or a rejected two-point fit), source AND target both < 2.0 ->
        count distribution: pure Poisson ("poisson") or, for clumped combo stats
        (c > 1.0), negative binomial ("neg-binomial").
      * 1 line (or a rejected two-point fit) otherwise -> one-point Normal.

    Two translation zones by distance from the nearest priced line:
      * TRUSTED (gap <= max(2.5, 0.35*level)): priced at full confidence, method as
        above -- byte-identical to the pre-discrepancy engine (golden-guarded).
      * DISCREPANCY (gap past the trusted gate but within Z_DISCREPANCY_CAP sigmas):
        priced then SHRUNK toward the 0.5 breakeven (see _shrink_keep), method
        suffixed '-discrepancy'. This surfaces the big high-variance DFS-vs-book
        gaps the line-unit gate used to drop, without letting them fabricate edge.

    Guards (return None): target off the board; source price in the tails where the
    inversion is unstable; gap past the trusted gate AND beyond the sigma cap.

    `league` scopes the dispersion lookup (dispersion_c). It is back-compat-optional:
    None (a positional/pre-scope call) searches every league bucket for prop_type,
    reproducing the old flat lookup exactly."""
    target = float(target_line)
    if target <= 0:
        return None
    by_line = {}
    for ln, p in points:
        if ln is None or p is None:
            continue
        by_line[float(ln)] = float(p)   # collapse duplicate lines
    pts = sorted(by_line.items())
    if not pts:
        return None
    nearest_line, nearest_p = min(pts, key=lambda lp: abs(lp[0] - target))
    gap = abs(target - nearest_line)
    trust_gate = max(2.5, 0.35 * max(target, nearest_line))
    # Sigma-scaled distance: the trusted gate is in LINE units, so past it we judge
    # priceability in the prop's OWN dispersion. Beyond Z_DISCREPANCY_CAP sigmas the
    # tail projection is guesswork, not translation.
    sigma_local = _resolve_c(prop_type, league) * math.sqrt(max(nearest_line, 1.0))
    z = gap / sigma_local
    if gap > trust_gate and z > Z_DISCREPANCY_CAP:
        return None

    result = _translate_core(pts, target, nearest_line, nearest_p, prop_type, league)
    if result is None:
        return None
    p, method = result
    if gap <= trust_gate:
        return p, method   # trusted zone: byte-identical to the pre-discrepancy engine

    # Discrepancy zone: shrink toward the 0.5 breakeven (proportional to the sigma-gap,
    # inverse to prior quality) and flag the method so the caller emits a distinct tier.
    keep = _shrink_keep(z, prop_type, league)
    return 0.5 + (p - 0.5) * keep, method + "-discrepancy"
