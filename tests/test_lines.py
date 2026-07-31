import math

from edge.lines import (DEFAULT_DISPERSION, _poisson, dispersion_c, phi,
                        phi_inv, translate_p_over)

PP_BREAKEVEN = 0.549280   # 1/PP_BASE, the DFS bar the translated edge clears


def test_phi_inv_matches_known_quantiles():
    assert abs(phi_inv(0.975) - 1.959964) < 1e-4
    assert abs(phi_inv(0.5) - 0.0) < 1e-4
    assert abs(phi_inv(0.05) - (-1.644854)) < 1e-4


def test_phi_and_phi_inv_round_trip():
    assert abs(phi(0.0) - 0.5) < 1e-12
    for x in (-2.1, -0.4, 0.0, 0.9, 2.3):
        assert abs(phi_inv(phi(x)) - x) < 1e-6


def test_self_translation_returns_input_p():
    # Translating a line to ITSELF must return ~the input p (sign-convention guard).
    p, method = translate_p_over([(6.5, 0.58)], 6.5, "Points")
    assert method == "one-point-normal"
    assert abs(p - 0.58) < 1e-6


def test_users_scenario_big_over_edge():
    # Books price 25.5 at p_over ~.52; DFS offers 20.5 -> a large translated Over.
    p, method = translate_p_over([(25.5, 0.52)], 20.5, "Points")
    assert method == "one-point-normal"
    assert p > 0.70
    assert (p - PP_BREAKEVEN) > 0.15   # huge edge vs the PP breakeven


def test_half_point_case_modest_positive_edge():
    # DFS 4.0 vs a book 4.5 priced near even -> a modest, positive Over edge.
    p, method = translate_p_over([(4.5, 0.50)], 4.0, "Total Bases")
    assert method == "one-point-normal"
    assert 0.0 < (p - PP_BREAKEVEN) < 0.10


def test_two_point_normal_interpolates():
    # Two book lines bracket the DFS line -> exact-fit Normal between them.
    p, method = translate_p_over([(20.5, 0.62), (24.5, 0.44)], 22.5, "Points")
    assert method == "two-point-normal"
    assert 0.44 < p < 0.62   # monotone between the two priced points


def test_gap_guard_rejects_beyond_sigma_cap():
    # A role player booked at 8.5, DFS lists a star-level 25.5 -> 17 pts (~3.5 sigma
    # for a WNBA points c=1.683): past the discrepancy sigma cap, genuinely
    # unpriceable -> None. (At the old c=1.35 the canonical 25.5 -> 2.5 drop was
    # ~3.4 sigma; the wider calibrated c pushes a same-source drop back inside the
    # cap, so we re-hit the >3-sigma zone with an equivalent low-source extrapolation.)
    assert translate_p_over([(8.5, 0.52)], 25.5, "Points") is None


def test_wide_gap_surfaces_as_shrunk_discrepancy():
    # 25.5 -> 10.5 (15 pts, ~1.8 sigma at c=1.683) is past the trusted LINE-unit gate
    # but within the sigma cap: it used to return None (invisible); now it translates
    # but is shrunk toward the 0.5 breakeven and flagged '-discrepancy'.
    res = translate_p_over([(25.5, 0.52)], 10.5, "Points")
    assert res is not None
    p, method = res
    assert method.endswith("-discrepancy")
    # full (unshrunk) translation would be strongly Over (>.7); the shrink pulls it
    # toward 0.5 without crossing it.
    full, _ = translate_p_over([(25.5, 0.52)], 20.5, "Points")   # a trusted, unshrunk over
    assert 0.5 < p < full


def test_discrepancy_shrink_is_monotone_in_gap_and_prior_quality():
    # Three targets all in the discrepancy zone (source 25.5, trusted gate ~8.9 pts):
    # a wider gap shrinks harder toward 0.5 even though the raw translation grows more
    # extreme, so the net |p - 0.5| falls monotonically.
    near, nm = translate_p_over([(25.5, 0.35)], 14.5, "Points")   # gap 11, ~1.3 sigma (c=1.683)
    mid, mm = translate_p_over([(25.5, 0.35)], 10.5, "Points")    # gap 15, ~1.8 sigma (c=1.683)
    far, fm = translate_p_over([(25.5, 0.35)], 6.5, "Points")     # gap 19, ~2.2 sigma (c=1.683)
    assert nm.endswith("-discrepancy") and mm.endswith("-discrepancy") and fm.endswith("-discrepancy")
    assert abs(near - 0.5) > abs(mid - 0.5) > abs(far - 0.5)
    # A calibrated MLB prior shrinks LESS than an uncalibrated one at the same sigma-gap.
    # Total Bases (mlb, FITTED c=1.376) vs a bare-default stat, matched geometry.
    cal, cm = translate_p_over([(8.5, 0.35)], 5.5, "Total Bases", league="mlb")
    bare, bm = translate_p_over([(8.5, 0.35)], 5.5, "No Such Stat", league="mlb")
    assert cm.endswith("-discrepancy") and bm.endswith("-discrepancy")
    assert abs(cal - 0.5) > abs(bare - 0.5)


def test_trusted_zone_unchanged_by_discrepancy_logic():
    # A gap inside the trusted LINE-unit gate returns the plain method, unshrunk —
    # byte-identical to the pre-discrepancy engine.
    p, method = translate_p_over([(25.5, 0.52)], 20.5, "Points")   # gap 5 < 0.35*25.5
    assert method == "one-point-normal"                            # no '-discrepancy' suffix


def test_poisson_path_on_low_count_gap():
    # Both lines < 2.0 -> pure Poisson survival translation.
    res = translate_p_over([(0.5, 0.60)], 1.5, "Strikeouts")
    assert res is not None
    p, method = res
    assert method == "poisson"
    assert 0.0 < p < 0.60   # higher line -> lower over prob


def test_guards_reject_tail_prices_and_bad_targets():
    assert translate_p_over([(6.5, 0.97)], 6.0, "Points") is None   # source in the tail
    assert translate_p_over([(6.5, 0.50)], 0.0, "Points") is None   # target off the board
    assert translate_p_over([], 6.0, "Points") is None              # nothing to translate


# --- two-point scale guard (defect 1) ---

def test_degenerate_two_point_falls_back_to_one_point():
    # Live Kahleah Copper shape: two adjacent WNBA points lines devigged independently to
    # near-.50 imply sigma ~ 18 (a real WNBA points sd is ~7 at c=1.683) -> the two-point
    # solve is rejected and we fall back to the one-point Normal from the nearest line
    # (20.5). The buggy code returned ~0.40 here (a fabricated +19.7 edge at the top of the
    # board); the honest fall-back is a small over-prob at the far 29.5 target (~0.11 at the
    # calibrated c=1.683, vs ~0.09 at the old c=1.35 -- both far below the buggy ~0.40).
    p, method = translate_p_over([(19.5, 0.50), (20.5, 0.4785)], 29.5, "Points")
    assert method == "one-point-normal"
    assert p < 0.15                                                 # small, NOT the buggy ~0.40
    exact, _ = translate_p_over([(20.5, 0.4785)], 29.5, "Points")   # nearest-line one-point
    assert abs(p - exact) < 1e-12


def test_inverted_two_point_falls_back_never_clamps():
    # Higher line carries the HIGHER p_over -> solved sigma is NEGATIVE. The buggy clamp
    # max(sigma, SIGMA_FLOOR) turned it into an ultra-confident fit (~0). Must fall back.
    p, method = translate_p_over([(20.5, 0.45), (24.5, 0.55)], 22.5, "Points")
    assert method == "one-point-normal"
    assert p > 0.10                                                 # not clamped to ~0
    exact, _ = translate_p_over([(20.5, 0.45)], 22.5, "Points")
    assert abs(p - exact) < 1e-12


def test_well_separated_two_point_still_solves_exactly():
    # Well-separated lines with a sane implied sigma (~9.8, inside the Points cap) keep the
    # exact two-point solve and method.
    p, method = translate_p_over([(20.5, 0.55), (25.5, 0.35)], 22.5, "Points")
    assert method == "two-point-normal"
    assert 0.35 < p < 0.55                                          # monotone between points


def test_sub_one_line_separation_falls_back():
    # Lines < 1.0 apart carry no reliable scale against devig noise even when the implied
    # sigma looks sane -> fall back to the one-point translation from the nearest line.
    p, method = translate_p_over([(20.0, 0.60), (20.5, 0.55)], 22.5, "Points")
    assert method == "one-point-normal"
    exact, _ = translate_p_over([(20.5, 0.55)], 22.5, "Points")
    assert abs(p - exact) < 1e-12


# --- negative-binomial low-count combo path (defect 2) ---

def test_count_path_c_one_is_pure_poisson():
    # A unit-increment stat (default dispersion c == 1.0) keeps the exact pure-Poisson path.
    p, method = translate_p_over([(0.5, 0.55)], 1.5, "Strikeouts")
    assert method == "poisson"
    assert abs(p - _poisson(0.5, 0.55, 1.5)) < 1e-9


def test_hrr_neg_binomial_lowers_p_under_vs_poisson():
    # Combo stat (HRR, c=1.30): clumped increments (one HR adds 3+ at once) put MORE mass on
    # X>=2 than Poisson, so P(under 1.5) is LOWER than pure Poisson reports (the honesty fix).
    p_over, method = translate_p_over([(0.5, 0.52)], 1.5, "Hits+Runs+RBIs")
    assert method == "neg-binomial"
    p_under = 1.0 - p_over
    poisson_p_under = 1.0 - _poisson(0.5, 0.52, 1.5)
    assert p_under < poisson_p_under                                # honesty direction
    assert 0.60 < p_under < 0.85


def test_neg_binomial_round_trip_returns_input_p():
    # Translating to the SAME line under the NB path must return ~the input p_over.
    p, method = translate_p_over([(0.5, 0.52)], 0.5, "Hits+Runs+RBIs")
    assert method == "neg-binomial"
    assert abs(p - 0.52) < 1e-6


def test_count_survival_matches_poisson_path_at_c_one():
    # The unified (k, mu, c) survival wrapper must be BYTE-identical to the pure
    # Poisson survival at c == 1.0 (the calibrator's count-path inversion depends on it).
    from edge.lines import _count_survival, _poisson_survival
    for k, mu in ((0, 0.7), (1, 1.5), (3, 2.8)):
        assert _count_survival(k, mu, 1.0) == _poisson_survival(k, mu)


# --- league-scoped dispersion accessor (foundation fix) ---

def test_dispersion_c_defaults_to_mlb_for_backcompat():
    # No league arg -> the 'mlb' bucket, byte-identical to the old flat lookup for
    # every existing MLB caller (mirrors intake.variance_class's league='mlb' default).
    assert dispersion_c("Total Bases") == 1.376
    assert dispersion_c("Hits+Runs+RBIs") == 1.412
    assert dispersion_c("Hits") == 1.102
    assert dispersion_c("Singles") == 0.83


def test_dispersion_c_scopes_by_league_no_cross_league_collision():
    # The core fix: LoL and CS2 share the SAME canonical 'Kills (Maps 1-2)' string.
    # Each resolves to its OWN league-scoped c (lol 1.10 near-Poisson, cs2 1.40
    # over-dispersed), so CS2 can NEVER silently read LoL's dispersion.
    assert dispersion_c("Kills (Maps 1-2)", "lol") == 1.10
    assert dispersion_c("Kills (Map 1)", "lol") == 1.10
    assert dispersion_c("Kills (Maps 1-2)", "cs2") == 1.40
    assert dispersion_c("Kills (Map 1)", "cs2") == 1.40
    assert dispersion_c("Kills (Maps 1-2)", "cs2") != dispersion_c("Kills (Maps 1-2)", "lol")


def test_dispersion_c_wnba_and_tennis_buckets():
    # Points/Pts+Asts/Pts+Rebs FITTED from the 2026-07-19 calibration; Pts+Rebs+Asts
    # HELD at its conservative prior (fitted 1.523 but its 90% CI covered the 1.45 prior).
    assert dispersion_c("Points", "wnba") == 1.683
    assert dispersion_c("Pts+Asts", "wnba") == 1.627
    assert dispersion_c("Pts+Rebs", "wnba") == 1.611
    assert dispersion_c("Pts+Rebs+Asts", "wnba") == 1.45
    assert dispersion_c("Total Games", "tennis") == 1.15


def test_dispersion_c_wnba_holds_reconfirmed_by_2026_07_20_report():
    # The 2026-07-20 report re-fit all four still-held WNBA props against a wider
    # window; NONE clear PR #90's three gates (trusted n >= 150, 90% CI excludes
    # the old prior, cross-line log-loss improves), so nothing moves:
    #   Pts+Rebs+Asts fitted 1.505 (n=278) -- CI 1.388-1.615 still covers 1.45 AND
    #     log-loss is exactly tied (0.6846 vs 0.6846).
    #   Rebounds fitted 1.087 (n=254) -- CI 1.008-1.169 still covers 1.15 AND
    #     log-loss is worse (0.6559 -> 0.6567).
    #   Assists fitted 1.058 (n=189) -- CI now excludes 1.25, but log-loss is
    #     worse (0.6888 -> 0.6964).
    #   3-Pointers Made fitted 1.077 (n=177) -- CI now excludes 1.20, but
    #     log-loss is worse (0.7155 -> 0.7348).
    assert dispersion_c("Pts+Rebs+Asts", "wnba") == 1.45
    assert dispersion_c("Rebounds", "wnba") == 1.15
    assert dispersion_c("Assists", "wnba") == 1.25
    assert dispersion_c("3-Pointers Made", "wnba") == 1.20


def test_dispersion_c_unknown_prop_or_league_falls_to_default():
    assert dispersion_c("No Such Prop", "mlb") == DEFAULT_DISPERSION
    assert dispersion_c("Points", "no_such_league") == DEFAULT_DISPERSION


def test_dispersion_c_normalizes_league_like_variance_class():
    # League is normalized (strip + lowercase) exactly as intake.variance_class does.
    assert dispersion_c("Points", "WNBA") == 1.683
    assert dispersion_c("Kills (Map 1)", " LoL ") == 1.10


def test_translate_p_over_no_league_reproduces_flat_lookup():
    # Positional prop_type, NO league (the pre-scope call shape) must still resolve
    # WNBA's Points c and price identically to an explicit league='wnba'.
    p_none, _ = translate_p_over([(25.5, 0.52)], 20.5, "Points")
    p_lg, _ = translate_p_over([(25.5, 0.52)], 20.5, "Points", league="wnba")
    assert abs(p_none - p_lg) < 1e-12


def test_translate_p_over_threads_league_into_dispersion():
    # A LoL Kills line-gap prices through c=1.10; a would-be CS2 collision falls to
    # DEFAULT (1.0) and yields a DIFFERENT price -> the lookup is truly league-scoped.
    lol, _ = translate_p_over([(4.5, 0.55)], 3.5, "Kills (Map 1)", league="lol")
    cs2, _ = translate_p_over([(4.5, 0.55)], 3.5, "Kills (Map 1)", league="cs2")
    assert lol != cs2
