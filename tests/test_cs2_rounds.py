"""CS2 expected-rounds model -- monotone interpolation over the simulated
lookup table (race-to-13 MR12 + chainable MR3 overtime, 60k maps/point;
research: docs/research/2026-07-12-projection-predictors-addendum.md, CS2
section). Anchor recovery + symmetry + monotonicity + SD-inflation +
realistic-range + p_overtime coverage. Pure/stdlib, no network."""
import pytest

from edge.projection.cs2_rounds import (
    SD_INFLATION_FACTOR,
    expected_rounds,
    p_overtime,
)


def test_anchor_e_r_recovered_at_even_map():
    e_r, _ = expected_rounds(0.500)
    assert e_r == pytest.approx(23.13, abs=1e-6)


def test_anchor_e_r_recovered_at_0_852():
    e_r, _ = expected_rounds(0.852)
    assert e_r == pytest.approx(21.56, abs=1e-6)


def test_symmetry_favorite_and_underdog_mirror():
    # a 0.30-favorite (W=0.70... wait, |0.3-0.5| == |0.7-0.5| == 0.2) and a
    # 0.30-underdog map share the same distance from a coin-flip, so must
    # give identical E[R]/SD -- the table is keyed on d = |w_map - 0.5|.
    e_r_dog, sd_dog = expected_rounds(0.3)
    e_r_fav, sd_fav = expected_rounds(0.7)
    assert e_r_dog == pytest.approx(e_r_fav)
    assert sd_dog == pytest.approx(sd_fav)


def test_e_r_monotonically_decreases_as_w_moves_from_even():
    ws = [0.50, 0.60, 0.70, 0.80, 0.852, 0.90, 0.94, 0.97, 0.985]
    e_rs = [expected_rounds(w)[0] for w in ws]
    for a, b in zip(e_rs, e_rs[1:]):
        assert b <= a  # non-increasing as |W-0.5| grows


def test_sd_inflation_applied_at_anchor():
    # raw sim SD at the even-map anchor is 4.85; the returned SD must be
    # inflated by SD_INFLATION_FACTOR (documented economy-snowball
    # round-autocorrelation adjustment, default +17.5%).
    _, sd = expected_rounds(0.500)
    assert sd == pytest.approx(4.85 * SD_INFLATION_FACTOR)
    assert SD_INFLATION_FACTOR == pytest.approx(1.175)


def test_sd_inflation_applied_at_second_anchor():
    _, sd = expected_rounds(0.852)
    assert sd == pytest.approx(4.44 * SD_INFLATION_FACTOR)


def test_realistic_midrange_e_r_in_expected_band():
    # research: "usable W ~= 0.50-0.88 ... E[R] realistically lives in ~21-23.5"
    ws = [0.50 + 0.02 * i for i in range(19)]  # 0.50 .. 0.86 step 0.02
    for w in ws:
        e_r, _ = expected_rounds(w)
        assert 21.0 <= e_r <= 23.5


def test_p_overtime_interpolates_known_anchors():
    assert p_overtime(0.500) == pytest.approx(0.162, abs=1e-6)
    assert p_overtime(0.852) == pytest.approx(0.10, abs=1e-6)


def test_p_overtime_decreases_as_map_gets_more_lopsided():
    ps = [p_overtime(w) for w in (0.50, 0.70, 0.852, 0.94, 0.985)]
    for a, b in zip(ps, ps[1:]):
        assert b <= a


def test_p_overtime_docstring_flags_unvalidated():
    # HARD GATE from the research: P(OT) magnitude conflicts with
    # book-implied rates and must be backtested before use as a live
    # settlement parameter -- the docstring must carry that warning.
    doc = p_overtime.__doc__ or ""
    assert "UNVALIDATED" in doc


def test_w_map_beyond_table_holds_last_anchor():
    # w_map outside the sane realistic range clamps rather than
    # extrapolating/crashing; beyond the last anchor, the endpoint holds.
    e_r_at_bound, sd_at_bound = expected_rounds(0.985)
    e_r_beyond, sd_beyond = expected_rounds(0.999)
    assert e_r_beyond == pytest.approx(e_r_at_bound)
    assert sd_beyond == pytest.approx(sd_at_bound)

    e_r_lo_bound, _ = expected_rounds(0.015)
    e_r_lo_beyond, _ = expected_rounds(0.001)
    assert e_r_lo_beyond == pytest.approx(e_r_lo_bound)
