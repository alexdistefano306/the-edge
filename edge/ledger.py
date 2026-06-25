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
