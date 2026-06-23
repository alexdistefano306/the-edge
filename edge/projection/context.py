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
