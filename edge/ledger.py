"""Real-money slip payout math (Build 2). Pure, table-driven. Mirrored in
dashboard/lib/ledger.ts. The entry multiplier uses the all-correct / 0-loss row;
the loss rows feed Build 2b auto-settlement only."""

PRIZEPICKS_POWER = {2: 3, 3: 6, 4: 10, 5: 20, 6: 25}
PRIZEPICKS_FLEX = {3: 3, 4: 6, 5: 10, 6: 12.5}           # all-correct payout
# PrizePicks Flex partial payouts, keyed [size][hits] -> total-return multiplier. PP legs
# are flat 1.0x, so these apply directly (no per-leg scaling). Fewer hits than the lowest
# row listed = total loss.
PRIZEPICKS_FLEX_PARTIAL = {
    3: {2: 1.0},
    4: {3: 1.5},
    5: {4: 2.0, 3: 0.4},
    6: {5: 2.0, 4: 0.4},
}
UNDERDOG_STANDARD = {2: 3.5, 3: 6.5, 4: 10, 5: 20, 6: 35, 7: 65, 8: 120}
UNDERDOG_FLEX_0 = {3: 3.25, 4: 6, 5: 10, 6: 25, 7: 40, 8: 80}   # 0 losses
UNDERDOG_FLEX_1 = {3: 1.09, 4: 1.5, 5: 2.5, 6: 2.6, 7: 2.75, 8: 3}  # 1 loss
UNDERDOG_FLEX_2 = {6: 0.25, 7: 0.5, 8: 1}                       # 2 losses

_PP_KIND = ("prizepicks", "pp")
_UD_KIND = ("underdog", "ud")


def american_to_decimal(american):
    """Total decimal return per $1 for single-bet books."""
    a = float(american)
    return 1.0 + (100.0 / -a if a < 0 else a / 100.0)


def _platform_kind(platform):
    name = str(platform or "").lower()
    if any(k in name for k in _PP_KIND):
        return "pp"
    if any(k in name for k in _UD_KIND):
        return "ud"
    return "single"  # Fliff / Rebet / Onyx / Sleeper single-bet


def multiplier_for(platform, play_type, size, leg_multipliers, american=None):
    """Entry multiplier for a slip. Underdog scales the base by the product of each
    leg's payout multiplier; PrizePicks legs are flat 1.0x. Single-bet books use the
    leg's american odds as a decimal (size 1). Raises KeyError on an unsupported size."""
    kind = _platform_kind(platform)
    if kind == "single":
        return american_to_decimal(american)
    flex = str(play_type).lower() == "flex"
    if kind == "pp":
        base = (PRIZEPICKS_FLEX if flex else PRIZEPICKS_POWER)[size]
        return float(base)
    base = (UNDERDOG_FLEX_0 if flex else UNDERDOG_STANDARD)[size]
    product = 1.0
    for m in leg_multipliers:
        product *= float(m)
    return float(base) * product


def leg_hit(actual, line, side):
    """True if a leg won: an Over hits when the actual value clears the line, an Under
    when it stays below. DFS lines are half-points, so exact ties don't occur."""
    a, l = float(actual), float(line)
    return a < l if str(side).lower() == "under" else a > l


def _flex_partial_multiplier(platform, size, hits, leg_hits, leg_multipliers):
    """Total-return multiplier for a Flex slip with >=1 miss, or None when it doesn't pay
    (more misses than any tier covers). PrizePicks pays a flat table per (size, hits).
    Underdog pays the miss-tier base scaled by the product of the SURVIVING legs' payout
    multipliers — a losing leg forfeits its multiplier (Underdog flexed-payout rule)."""
    kind = _platform_kind(platform)
    if kind == "pp":
        return PRIZEPICKS_FLEX_PARTIAL.get(size, {}).get(hits)
    if kind == "ud":
        misses = size - hits
        base = (UNDERDOG_FLEX_1 if misses == 1 else UNDERDOG_FLEX_2 if misses == 2 else {}).get(size)
        if base is None:
            return None
        mults = leg_multipliers if leg_multipliers is not None else [1.0] * len(leg_hits)
        surviving = 1.0
        for h, m in zip(leg_hits, mults):
            if h:
                surviving *= float(m)
        return float(base) * surviving
    return None  # single-bet / Sleeper: no Flex partial concept


def settle_slip(platform, play_type, size, stake, entry_multiplier, leg_hits, leg_multipliers=None):
    """Settle a slip from per-leg hit booleans. Returns (result, hits, actual_pl).

    Power is all-or-nothing: every leg must hit to win, else the stake is lost. A
    fully-hit Flex wins at its entry multiplier. A Flex with misses pays a partial tier
    (PrizePicks flat table; Underdog miss-tier x surviving legs' multipliers) — settled as
    "Partial"; if no tier covers the miss count, it's a "Loss". `leg_multipliers` (parallel
    to `leg_hits`) is only needed for Underdog Flex partials with boosted legs."""
    hits = sum(1 for h in leg_hits if h)
    if hits == size:
        return "Win", hits, stake * entry_multiplier - stake
    if str(play_type).lower() != "flex":
        return "Loss", hits, -stake
    mult = _flex_partial_multiplier(platform, size, hits, leg_hits, leg_multipliers)
    if mult is None:
        return "Loss", hits, -stake
    return "Partial", hits, stake * mult - stake
