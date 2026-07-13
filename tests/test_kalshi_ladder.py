"""Ladder -> line: Kalshi publishes P(X>=k) at rungs (10,15,20,...); convert to
P(over L). Over L means X > L, i.e. X >= floor(L)+1. Direct read when the
threshold is a rung; else log-linear interpolation on the (monotone) survival."""
from edge.kalshi_ladder import p_over

RUNGS = [(10, 0.82), (15, 0.55), (20, 0.30), (25, 0.14), (30, 0.05)]


def test_half_integer_line_on_a_rung_is_direct_read():
    # line 24.5 -> over = X >= 25 -> exactly the 25 rung
    assert p_over(RUNGS, 24.5) == 0.14


def test_integer_line_uses_floor_plus_one():
    # line 25 -> over = X > 25 -> X >= 26 (not the 25 rung)
    v = p_over(RUNGS, 25)
    assert 0.05 < v < 0.14  # between rung 25 (0.14) and 30 (0.05)


def test_between_rungs_interpolates_monotone():
    # line 27.5 -> X >= 28, between rung 25 (0.14) and 30 (0.05); monotone-decreasing
    v = p_over(RUNGS, 27.5)
    assert 0.05 < v < 0.14
    # closer to 30 than to 25 (28 is 3 above 25, 2 below 30)
    assert v < p_over(RUNGS, 26.5)  # X>=27 higher survival than X>=28


def test_out_of_range_returns_none():
    assert p_over(RUNGS, 40.5) is None      # X>=41, far above top rung 30
    assert p_over(RUNGS, 2.5) is None        # X>=3, far below bottom rung 10


def test_single_rung_only_direct_or_none():
    assert p_over([(20, 0.4)], 19.5) == 0.4  # X>=20 direct
    assert p_over([(20, 0.4)], 27.5) is None # no second rung to interpolate
