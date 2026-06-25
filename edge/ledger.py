"""Real-money slip payout math (Build 2). Pure, table-driven. Mirrored in
dashboard/lib/ledger.ts. The entry multiplier uses the all-correct / 0-loss row;
the loss rows feed Build 2b auto-settlement only."""

PRIZEPICKS_POWER = {2: 3, 3: 6, 4: 10, 5: 20, 6: 25}
PRIZEPICKS_FLEX = {3: 3, 4: 6, 5: 10, 6: 12.5}           # all-correct payout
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


def settle_slip(platform, play_type, size, stake, entry_multiplier, leg_hits):
    """Settle a slip from per-leg hit booleans. Returns (result, hits, actual_pl).

    Power is all-or-nothing: every leg must hit to win, else the stake is lost. A
    fully-hit Flex also wins at its entry multiplier. A Flex with one or more misses
    returns ("Partial", hits, None) — flagged for manual settlement — because the
    per-platform Flex partial-payout rows are not yet verified (Build 2b follow-up;
    PrizePicks Flex partial rows were never supplied)."""
    hits = sum(1 for h in leg_hits if h)
    if hits == size:
        return "Win", hits, stake * entry_multiplier - stake
    if str(play_type).lower() == "flex":
        return "Partial", hits, None
    return "Loss", hits, -stake
