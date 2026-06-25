import pytest
from edge.ledger import (
    PRIZEPICKS_POWER, PRIZEPICKS_FLEX, UNDERDOG_STANDARD,
    UNDERDOG_FLEX_0, UNDERDOG_FLEX_1, UNDERDOG_FLEX_2,
    multiplier_for, american_to_decimal,
)


def test_tables_match_spec():
    assert PRIZEPICKS_POWER[2] == 3 and PRIZEPICKS_POWER[6] == 25
    assert PRIZEPICKS_FLEX[3] == 3 and PRIZEPICKS_FLEX[6] == 12.5
    assert UNDERDOG_STANDARD[2] == 3.5 and UNDERDOG_STANDARD[8] == 120
    assert UNDERDOG_FLEX_0[3] == 3.25 and UNDERDOG_FLEX_1[3] == 1.09 and UNDERDOG_FLEX_2[6] == 0.25


def test_prizepicks_power_uses_flat_base():
    # PP legs are 1.0x; leg multipliers are ignored.
    assert multiplier_for("PrizePicks", "Power", 3, [1.0, 1.0, 1.0]) == pytest.approx(6.0)
    assert multiplier_for("PrizePicks", "Power", 5, []) == pytest.approx(20.0)


def test_prizepicks_flex_uses_all_correct_base():
    assert multiplier_for("PrizePicks", "Flex", 6, []) == pytest.approx(12.5)


def test_underdog_standard_scales_by_leg_multipliers():
    # base 6.5 (3-pick) x product of per-leg payout multipliers
    assert multiplier_for("Underdog", "Power", 3, [1.0, 1.0, 1.0]) == pytest.approx(6.5)
    assert multiplier_for("Underdog", "Power", 3, [1.2, 1.0, 1.0]) == pytest.approx(7.8)


def test_underdog_flex_uses_zero_loss_base_for_entry():
    assert multiplier_for("Underdog", "Flex", 4, [1.0, 1.0, 1.0, 1.0]) == pytest.approx(6.0)


def test_single_bet_book_uses_leg_decimal_odds():
    # Fliff/Rebet/Onyx: Power size 1, multiplier from the leg's american odds.
    assert american_to_decimal(-110) == pytest.approx(1.9091, abs=1e-4)
    assert multiplier_for("Fliff", "Power", 1, [], american=-110) == pytest.approx(1.9091, abs=1e-4)


def test_unknown_size_raises():
    with pytest.raises(KeyError):
        multiplier_for("PrizePicks", "Power", 9, [])
