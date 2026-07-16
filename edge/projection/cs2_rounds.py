"""CS2 expected-rounds-per-map model (research: docs/research/2026-07-12-
projection-predictors-addendum.md, CS2 section). `kills_map = KPR_adj *
E[Rounds_map]`, but no book prices rounds, so `E[Rounds]` has to be modeled
from the map win probability -- and it is the dominant source of kill
variance after per-round skill.

Round structure is confirmed race-to-13 (MR12, max 12 rounds/half) with
chainable MR3 overtime (3 rounds/side, first-to-4 wins the OT block,
chainable at 3-3). The research's proposed closed forms
`E[R] = 24.7 - 12.9*|W-0.5|` / `SD[R] = 5.52 - 5.07*|W-0.5|` were REFUTED by
the adversarial pass: a line `y = a - b*|x-c|` must equal its intercept `a`
exactly at the vertex, but at W=0.5 the fitted intercepts miss the
simulation's own values (23.13, 4.85) by 1.57 rounds (6.8%) / 0.67 (14%),
while the W=0.852 point misses in the opposite direction -- a badly-fit
line, not a constant offset. Do NOT resurrect those formulas. Instead this
module interpolates the SIMULATED lookup table directly (race-to-13 MR12 +
chainable MR3 OT, 60k maps/point, seed 7) -- the source of truth per the
research's own instruction ("Interpolate the lookup table or refit").

Symmetry: the sim table is naturally symmetric in `d = |w_map - 0.5|` (a
0.30-favorite and a 0.30-underdog map play out the same distribution of
round counts -- only which SIDE wins differs, not how many rounds the map
takes), so every anchor table here is keyed on `d`, not on `w_map` directly,
and a favorite/underdog pair at the same distance from a coin-flip always
resolve to the same table row.

Interpolation is linear in `d` for both E[R] and SD[R]; `w_map` is clamped
to the table's realistic domain first (a 0.985/0.015 favorite/underdog is
already an extreme -- the research notes realistic pro per-round skill
rarely pushes W past ~0.88 for maps that get bet on), and beyond the last
anchor the endpoint value holds flat rather than extrapolating.

JUDGMENT CALL (documented per the task, not silently decided): the research
addendum gives SD[R] as a confirmed simulation output at only two W points
(0.500 -> 4.85, 0.852 -> 4.44); at W=0.700/0.940/0.985 the addendum marks
SD as "--" (not simulated / not stated). Rather than fabricate numbers for
those gaps, `_SD_ANCHORS` below carries ONLY the two confirmed points, and
`expected_rounds` linearly interpolates between them and HOLDS the last
confirmed value (4.44) for any `d` beyond it -- exactly the same
"beyond-the-last-anchor hold the endpoint" rule already needed for the
w_map domain clamp, applied one anchor earlier for SD than for E[R]. E[R]
itself IS given at all five W points in the addendum table (0.500/0.700/
0.852/0.940/0.985, the middle two marked "~" as approximate rather than
missing), so `_ER_ANCHORS` uses the full five-point table.
"""

# Economy-snowball round autocorrelation: round outcomes in a CS2 map are
# NOT independent Bernoulli trials the way the sim assumes -- winning a
# round usually means winning the buy/economy battle too, which raises the
# odds of winning the NEXT round as well (and losing snowballs the same way
# via forced-buys). The research flags that this positive autocorrelation
# means the independent-Bernoulli simulation UNDERSTATES the true SD of the
# round count, and recommends inflating modeled SD ~15-20% pending an
# empirical fit. 1.175 (+17.5%) is the chosen point estimate -- the
# midpoint of that band -- exposed as a module constant so a later
# empirical refit only has to change one number.
SD_INFLATION_FACTOR = 1.175

# E[Rounds] anchors, keyed on d = |w_map - 0.5|. All five values are the
# simulated table from the research addendum (race-to-13 MR12 + chainable
# MR3 OT, 60k maps/point, seed 7); the W=0.700/0.940 rows are marked "~" in
# the source (approximate reads off the sim, not exact-to-the-hundredth)
# but are not missing data, unlike the SD gaps below.
_ER_ANCHORS = (
    (0.000, 23.13),  # W=0.500 (p_round 0.50) -- confirmed
    (0.200, 22.0),   # W=0.700 (p_round 0.55) -- approximate ("~22.0")
    (0.352, 21.56),  # W=0.852 (p_round 0.60) -- confirmed
    (0.440, 20.1),   # W=0.940 (p_round 0.65) -- approximate ("~20.1")
    (0.485, 18.6),   # W=0.985 (p_round 0.70) -- confirmed
)

# SD[Rounds] anchors (RAW, pre-inflation), keyed on d = |w_map - 0.5|. Only
# two points are confirmed simulation output (see the module docstring's
# judgment-call note) -- the gaps at d=0.200/0.440/0.485 are deliberately
# NOT fabricated here; they fall out of linear interpolation / endpoint-hold
# over just these two rows.
_SD_ANCHORS = (
    (0.000, 4.85),  # W=0.500 -- confirmed
    (0.352, 4.44),  # W=0.852 -- confirmed
)

# P(overtime) anchors, keyed on d = |w_map - 0.5|. See `p_overtime`'s
# docstring: this is UNVALIDATED simulation output, not a trusted
# settlement input. The W=0.985 row is stated in the research only as
# "<2%"; 0.02 is used here as the anchor value (a conservative upper bound
# on the stated ceiling, not the unstated smaller true figure).
_POT_ANCHORS = (
    (0.000, 0.162),  # W=0.500 -- simulated
    (0.352, 0.10),   # W=0.852 -- simulated
    (0.485, 0.02),   # W=0.985 -- simulated ("<2%" in the research)
)

# Realistic domain clamp for w_map: the research notes realistic pro
# per-round skill rarely pushes a map past ~W=0.985/0.015 (p_round ~0.70 at
# the far end of the sim table) -- beyond that the sim wasn't run and any
# "prediction" would be pure extrapolation into an unbet region.
_D_MAX = _ER_ANCHORS[-1][0]


def _clamp_w_map(w_map):
    """Clamp `w_map` to the table's realistic domain [0.5 - _D_MAX,
    0.5 + _D_MAX] (~[0.015, 0.985]) -- a sane range for a map that actually
    gets a DFS line posted. Values outside it hold at the nearest bound
    rather than extrapolating past simulated data."""
    lo, hi = 0.5 - _D_MAX, 0.5 + _D_MAX
    return min(max(float(w_map), lo), hi)


def _interp(d, anchors):
    """Linear interpolation of `anchors` (a tuple of (d, value) pairs,
    sorted ascending on d, d >= 0) at point `d`. `d` beyond the last anchor
    holds that anchor's value flat (documented endpoint-hold rule) rather
    than extrapolating; `d` at or below the first anchor (always d=0 in
    this module, and d = |w_map - 0.5| >= 0 by construction) returns the
    first anchor's value."""
    if d <= anchors[0][0]:
        return anchors[0][1]
    if d >= anchors[-1][0]:
        return anchors[-1][1]
    for (d0, v0), (d1, v1) in zip(anchors, anchors[1:]):
        if d <= d1:
            frac = (d - d0) / (d1 - d0)
            return v0 + frac * (v1 - v0)
    return anchors[-1][1]  # unreachable given the bounds checks above


def expected_rounds(w_map):
    """(E[Rounds], SD[Rounds]) for a single CS2 map given `w_map`, the map
    win probability (NOT the series moneyline -- see edge/devig_series.py
    for series->map inversion). Built by monotone linear interpolation, in
    d = |w_map - 0.5|, over the simulated race-to-13 MR12 + chainable MR3
    OT lookup table (60k maps/point) -- see the module docstring for why
    the closed-form fits were refuted and are not used here.

    `w_map` is clamped to the table's realistic domain first (module
    docstring / `_clamp_w_map`). The returned SD is the raw simulated SD
    inflated by `SD_INFLATION_FACTOR` for economy-snowball round
    autocorrelation that the independent-Bernoulli sim understates (see
    `SD_INFLATION_FACTOR`'s docstring) -- E[Rounds] needs no such
    correction; the sim's mean round count isn't biased by round-to-round
    correlation, only its spread is."""
    w_map = _clamp_w_map(w_map)
    d = abs(w_map - 0.5)
    e_r = _interp(d, _ER_ANCHORS)
    sd_raw = _interp(d, _SD_ANCHORS)
    return e_r, sd_raw * SD_INFLATION_FACTOR


def p_overtime(w_map):
    """P(the map goes to overtime) given `w_map`, by the same d-keyed linear
    interpolation as `expected_rounds`.

    !!! UNVALIDATED -- HARD GATE (research addendum, CS2 section) !!!
    These P(OT) decimals are raw simulation output with NO backtest against
    realized OT rates, and external evidence conflicts by roughly an ORDER
    OF MAGNITUDE (a thin ~1-2%-of-maps write-up vs. bookmaker "Yes OT" odds
    implying ~6-17%/map). This function exists to feed the variance model /
    a future backtest -- it is NOT a trusted settlement or live-pricing
    input until that backtest lands. Do not wire this into a projector's
    `mu`/`prob_over` output as a real parameter without first validating it
    against realized OT rates by map-win-probability bucket."""
    w_map = _clamp_w_map(w_map)
    d = abs(w_map - 0.5)
    return _interp(d, _POT_ANCHORS)
