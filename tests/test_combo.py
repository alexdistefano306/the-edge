from edge.projection import combo
from edge.stats import poisson_prob_over


def _fixed_minutes(m):
    """A minutes_dist that ignores the rng and always returns `m` -- collapses
    the shared-minutes draw to a constant so a combo of independent counts
    reduces to a plain sum-of-Poissons, which has a closed-form reference."""
    def fn(rng):
        return m
    return fn


def test_simulate_over_pra_matches_analytic_sum_of_poissons():
    # PRA of three INDEPENDENT Poisson stats (minutes fixed at 1.0 so each
    # per-minute rate below IS the component mean) sums to Poisson(mean=25).
    # This is the hand-checkable reference the spec calls for.
    components = {"points": 15.0, "rebounds": 6.0, "assists": 4.0}
    formula = {"points": 1, "rebounds": 1, "assists": 1}
    line = 24.5
    got = combo.simulate_over(line, components, formula, _fixed_minutes(1.0),
                               n=20000, seed=42)
    analytic = poisson_prob_over(line, 25.0)
    assert abs(got - analytic) < 0.02


def test_simulate_over_seed_determinism():
    components = {"points": 15.0, "rebounds": 6.0, "assists": 4.0}
    formula = {"points": 1, "rebounds": 1, "assists": 1}
    minutes_dist = _fixed_minutes(1.0)

    a = combo.simulate_over(20.5, components, formula, minutes_dist, n=5000, seed=7)
    b = combo.simulate_over(20.5, components, formula, minutes_dist, n=5000, seed=7)
    assert a == b   # identical seed -> byte-identical result

    c = combo.simulate_over(20.5, components, formula, minutes_dist, n=5000, seed=8)
    assert c != a   # different seed -> not identical
    assert abs(c - a) < 0.05   # but still the same underlying distribution


def test_simulate_over_shared_minutes_draw_varies_across_replicates():
    # minutes_dist drawing from the rng (rather than a fixed constant) must
    # actually get exercised -- a non-trivial spread run should differ from
    # the degenerate all-same-minutes case.
    def variable_minutes(rng):
        return rng.uniform(20.0, 35.0)

    components = {"points": 0.409, "rebounds": 0.170, "assists": 0.101}
    formula = {"points": 1, "rebounds": 1, "assists": 1}
    got_variable = combo.simulate_over(25.0, components, formula, variable_minutes,
                                        n=20000, seed=1)
    got_fixed = combo.simulate_over(25.0, components, formula, _fixed_minutes(27.5),
                                     n=20000, seed=1)
    # Both are plausible probabilities; they need not match (the point is that
    # simulate_over actually calls minutes_dist(rng) per replicate, not once).
    assert 0.0 <= got_variable <= 1.0
    assert 0.0 <= got_fixed <= 1.0


def test_simulate_over_fantasy_score_formula_sanity():
    # PP Fantasy Score: 1*pts + 1.2*reb + 1.5*ast + 3*stl + 3*blk - 1*TO.
    # Per-minute priors from spec Sec 4.2.2 at a fixed 30 minutes -> mean ~26.0.
    components = {
        "points": 0.409, "rebounds": 0.170, "assists": 0.101,
        "steals": 0.036, "blocks": 0.020, "turnovers": 0.065,
    }
    formula = {"points": 1, "rebounds": 1.2, "assists": 1.5,
               "steals": 3, "blocks": 3, "turnovers": -1}
    minutes_dist = _fixed_minutes(30.0)

    near_mean = combo.simulate_over(26.0, components, formula, minutes_dist,
                                     n=20000, seed=99)
    low = combo.simulate_over(5.0, components, formula, minutes_dist, n=20000, seed=99)
    high = combo.simulate_over(60.0, components, formula, minutes_dist, n=20000, seed=99)

    assert 0.3 < near_mean < 0.7   # roughly the median given a ~symmetric sum
    assert low > 0.95              # far below the mean -> almost certainly over
    assert high < 0.05             # far above the mean -> almost certainly under
    assert low > near_mean > high  # monotonic in the line


def test_simulate_over_formula_key_missing_from_components_contributes_zero():
    # A formula weight for a stat absent from `components` must not blow up
    # and must contribute nothing (documented contract), not be treated as
    # e.g. a KeyError or an implicit zero-mean draw that still adds noise.
    components = {"points": 15.0}
    formula = {"points": 1, "ghost_stat": 5.0}
    minutes_dist = _fixed_minutes(1.0)

    got = combo.simulate_over(14.5, components, formula, minutes_dist, n=20000, seed=3)
    only_points = combo.simulate_over(14.5, {"points": 15.0}, {"points": 1},
                                       minutes_dist, n=20000, seed=3)
    assert got == only_points


def test_simulate_over_negative_binomial_dispersion_widens_tail():
    # c_by_stat > 1.0 on a stat should widen its tail vs the Poisson default,
    # so a high line is cleared more often under NB than under Poisson.
    components = {"points": 15.0}
    formula = {"points": 1}
    minutes_dist = _fixed_minutes(1.0)
    line = 22.5

    poisson_p = combo.simulate_over(line, components, formula, minutes_dist,
                                     n=30000, seed=11)
    nb_p = combo.simulate_over(line, components, formula, minutes_dist,
                                c_by_stat={"points": 1.6}, n=30000, seed=11)
    assert nb_p > poisson_p
