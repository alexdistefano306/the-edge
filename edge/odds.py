"""Odds -> breakeven -> edge. Reasoning still picks the side; this only prices it.

DFS pays via the slip, not the tagged per-pick odds, so breakeven comes from the
most efficient standard slip's per-leg decimal scaled by the pick's payout
multiplier:  breakeven = 1 / (efficient_base_decimal * payout_multiplier).
American odds are only for single-bet books (reference / future build 3).
"""

# Most efficient *standard* slip per platform: {n_picks: total_multiplier}.
UNDERDOG_STANDARD = {2: 3.5, 3: 6.5, 4: 10, 5: 20, 6: 35, 7: 65, 8: 120}
PRIZEPICKS_POWER = {2: 3, 3: 6, 4: 10, 5: 20, 6: 25}


def efficient_base_decimal(slip_table):
    """Per-leg decimal of the most efficient slip (the size whose per-leg payout is
    highest = whose per-leg breakeven is lowest), assuming 1.0x legs."""
    return max(mult ** (1.0 / n) for n, mult in slip_table.items())


UD_BASE = efficient_base_decimal(UNDERDOG_STANDARD)   # 1.8708 (2-pick 3.5x)
PP_BASE = efficient_base_decimal(PRIZEPICKS_POWER)    # 1.8206 (5-pick 20x)


def dfs_breakeven(base_decimal, payout_multiplier):
    """Breakeven probability for a DFS leg priced off the efficient slip."""
    return 1.0 / (base_decimal * payout_multiplier)


def american_to_implied(american):
    """Breakeven implied by American odds (single-bet books / reference only)."""
    a = float(american)
    return (-a) / ((-a) + 100.0) if a < 0 else 100.0 / (a + 100.0)


def compute_edge(my_p, breakeven):
    """How far our probability clears the price, in probability points."""
    return my_p - breakeven
