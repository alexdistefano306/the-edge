"""Opponent-matchup factors (Phase D). Pure, defensible multipliers that scale a
player's base rate by how the opponent compares to league average. Defaults are
neutral (1.0), so a projection is unchanged when opponent data is missing — the
model degrades gracefully rather than guessing. Factors are clamped so noisy
small-sample opponent data can't swing a projection wildly."""

LEAGUE_K_PCT = 0.22    # ~22% of MLB plate appearances end in a strikeout
LEAGUE_BAA = 0.245     # league batting average against


def _clamp(x, lo=0.80, hi=1.25):
    return max(lo, min(hi, x))


def opp_k_factor(opp_team_k_pct, league_k_pct=LEAGUE_K_PCT):
    """Pitcher-strikeout matchup multiplier: the opposing lineup's K-rate relative
    to league. A lineup that whiffs more than average lifts the pitcher's expected
    Ks proportionally. Returns 1.0 (neutral) when data is missing."""
    if not opp_team_k_pct or not league_k_pct:
        return 1.0
    return _clamp(opp_team_k_pct / league_k_pct)


def opp_pitcher_factor(starter_baa, league_baa=LEAGUE_BAA):
    """Hitter matchup multiplier: the opposing starter's batting-average-against
    relative to league. A starter who allows more hits than average lifts the
    hitter's expected hits/total bases. Returns 1.0 (neutral) when data is missing."""
    if not starter_baa or not league_baa:
        return 1.0
    return _clamp(starter_baa / league_baa)


# --- small-sample shrinkage -------------------------------------------------
# Regress a noisy small-sample rate toward a league prior, weighted by how much
# the player has actually done. Stops a 4-game hot streak from posting a 93% lean;
# a full-season sample is barely moved.
LEAGUE_HITS_PER_PA = 0.21
LEAGUE_TB_PER_PA = 0.36
PSEUDO_PA = 30    # ~a week of plate appearances of regression for hitter rates
PSEUDO_BF = 40    # ~1.5 starts of batters faced for pitcher K%


def shrink(observed, n, prior, pseudo):
    """Regress `observed` toward `prior`. `n` and `pseudo` share a unit (plate
    appearances or batters faced). Large n -> ~observed; tiny/zero n -> ~prior."""
    if not n or n <= 0:
        return prior
    return (observed * n + prior * pseudo) / (n + pseudo)


# --- platoon + lineup-slot context (matchup ingestors) -----------------------
PSEUDO_PA_PLATOON = 60   # platoon splits are noisier than overall rates; regress harder


def platoon_factor(vs_rate, vs_n, base_rate, pseudo=PSEUDO_PA_PLATOON):
    """Multiplier for a hitter's rate given the opposing starter's hand: the vs-hand
    split shrunk toward the player's base rate by split sample size, then expressed
    relative to base and clamped. 1.0 (neutral) on any missing input."""
    if not base_rate or vs_rate is None or not vs_n:
        return 1.0
    return _clamp(shrink(vs_rate, vs_n, base_rate, pseudo) / base_rate)


# Slot -> expected plate appearances (league-typical, 2020s run environments).
EXPECTED_PA_BY_SLOT = {1: 4.7, 2: 4.6, 3: 4.5, 4: 4.4, 5: 4.3, 6: 4.2, 7: 4.0, 8: 3.9, 9: 3.7}
DEFAULT_EXPECTED_PA = 4.3


def expected_pa_for_slot(slot):
    """Expected PA for a posted lineup slot; the historical default when unposted."""
    return EXPECTED_PA_BY_SLOT.get(slot, DEFAULT_EXPECTED_PA)
