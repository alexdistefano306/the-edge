import pytest
from edge.ledger import (
    PRIZEPICKS_POWER, PRIZEPICKS_FLEX, PRIZEPICKS_FLEX_PARTIAL, UNDERDOG_STANDARD,
    UNDERDOG_FLEX_0, UNDERDOG_FLEX_1, UNDERDOG_FLEX_2,
    multiplier_for, american_to_decimal, leg_hit, settle_slip,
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


# --- Build 2b: settlement -----------------------------------------------------

def test_leg_hit_over_under():
    assert leg_hit(7, 6.5, "over") is True
    assert leg_hit(6, 6.5, "over") is False
    assert leg_hit(1, 1.5, "under") is True
    assert leg_hit(2, 1.5, "under") is False


def test_settle_power_all_hit_wins():
    # entry_multiplier is the stored slip multiplier; Win pays stake*mult - stake.
    result, hits, pl = settle_slip("Underdog", "Power", 2, 20, 4.04, [True, True])
    assert result == "Win"
    assert hits == 2
    assert pl == pytest.approx(20 * 4.04 - 20)


def test_settle_power_any_miss_loses():
    result, hits, pl = settle_slip("PrizePicks", "Power", 3, 10, 6.0, [True, True, False])
    assert result == "Loss"
    assert hits == 2
    assert pl == pytest.approx(-10)


def test_settle_flex_all_hit_wins():
    result, hits, pl = settle_slip("Underdog", "Flex", 4, 20, 6.0, [True, True, True, True])
    assert result == "Win"
    assert hits == 4
    assert pl == pytest.approx(20 * 6.0 - 20)


def test_prizepicks_flex_partial_table():
    assert PRIZEPICKS_FLEX_PARTIAL[3][2] == 1.0
    assert PRIZEPICKS_FLEX_PARTIAL[4][3] == 1.5
    assert PRIZEPICKS_FLEX_PARTIAL[5][4] == 2.0 and PRIZEPICKS_FLEX_PARTIAL[5][3] == 0.4
    assert PRIZEPICKS_FLEX_PARTIAL[6][5] == 2.0 and PRIZEPICKS_FLEX_PARTIAL[6][4] == 0.4


def test_settle_prizepicks_flex_partial():
    # PP legs are flat 1.0x, so the partial table value is the total-return multiplier.
    r5 = settle_slip("PrizePicks", "Flex", 6, 20, 12.5, [True] * 5 + [False])
    assert r5[0] == "Partial" and r5[1] == 5 and r5[2] == pytest.approx(20 * 2.0 - 20)
    r4 = settle_slip("PrizePicks", "Flex", 6, 20, 12.5, [True] * 4 + [False] * 2)
    assert r4[0] == "Partial" and r4[2] == pytest.approx(20 * 0.4 - 20)


def test_settle_prizepicks_flex_too_many_misses_loses():
    # 3/6 isn't in the partial table -> total loss.
    r = settle_slip("PrizePicks", "Flex", 6, 20, 12.5, [True] * 3 + [False] * 3)
    assert r[0] == "Loss" and r[2] == pytest.approx(-20)


def test_settle_underdog_flex_partial_rule_b_scales_by_surviving_legs():
    # 4-pick Flex, 1 miss. base FLEX_1[4]=1.5, scaled by the product of the SURVIVING
    # legs' multipliers (the missed leg's 1.5x is forfeited).
    result, hits, pl = settle_slip(
        "Underdog", "Flex", 4, 20, 6.0, [True, True, True, False],
        leg_multipliers=[1.2, 1.0, 1.0, 1.5],
    )
    assert result == "Partial" and hits == 3
    assert pl == pytest.approx(20 * (1.5 * 1.2) - 20)   # surviving product = 1.2


def test_settle_underdog_flex_partial_standard_legs():
    result, hits, pl = settle_slip(
        "Underdog", "Flex", 5, 10, 10.0, [True, True, True, True, False],
        leg_multipliers=[1, 1, 1, 1, 1],
    )
    assert result == "Partial" and pl == pytest.approx(10 * 2.5 - 10)   # FLEX_1[5]=2.5


def test_settle_underdog_flex_too_many_misses_loses():
    # 4-pick with 2 misses: FLEX_2 has no size-4 row -> total loss.
    result, hits, pl = settle_slip(
        "Underdog", "Flex", 4, 20, 6.0, [True, True, False, False], leg_multipliers=[1, 1, 1, 1],
    )
    assert result == "Loss" and pl == pytest.approx(-20)
