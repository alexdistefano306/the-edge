"""Tests for the tennis MODEL CORE (T3): `edge/projection/tennis.py` +
`edge/projection/tennis_context.py`. Verifies the Barnett-Clarke opponent
combine, Efron-Morris (James-Stein) small-sample shrinkage, ATP surface
weighting (WTA neutral in v1), the Elo-anchor logit-blend re-centering (the
subtle bit -- re-centered serves reproduce the blended match-win target), the
once-per-match `build_match_sim`, and the sim-backed `project` contract (reads a
PRE-BUILT sim off `stats`, never re-simulates; exact keys
{mu, prob_over, variance_class, data_gaps}). Pure, deterministic, no network.
"""
import pytest

from edge import sources
from edge.projection import tennis
from edge.projection import tennis_context as ctx
from edge.projection.registry import Projector
from edge.projection.tennis_markov import match_win_prob, set_win_prob

# Small replicate count keeps the suite snappy; the model logic is what's under
# test here (the MC engine itself is covered in test_tennis_sim at n=20000).
_N = 6000

_ATP_PRIOR = ctx.TOUR_PRIORS["atp"]


def _profile(serve=None, ret=None, ace=None, df=None, n=30):
    return {"serve_point_win": serve, "return_point_win": ret,
            "ace_rate": ace, "df_rate": df, "n_matches": n}


# ---------------------------------------------------------------------------
# Barnett-Clarke opponent combine
# ---------------------------------------------------------------------------


def test_barnett_clarke_strong_server_vs_weak_returner():
    # A strong server (serve well above tour avg) facing a weak returner (return
    # well below tour avg) must serve ABOVE the tour prior.
    p = ctx.barnett_clarke_serve(0.70, 0.30, _ATP_PRIOR)
    assert p > _ATP_PRIOR["serve"]


def test_barnett_clarke_average_players_return_tour_prior():
    # Two tour-average players -> server wins exactly the tour serve prior.
    p = ctx.barnett_clarke_serve(_ATP_PRIOR["serve"], _ATP_PRIOR["return"], _ATP_PRIOR)
    assert p == pytest.approx(_ATP_PRIOR["serve"], abs=1e-9)


def test_barnett_clarke_clamp_holds():
    # An extreme combine is clamped into the sane serve band, never > the cap.
    raw = ctx.barnett_clarke_serve(0.98, 0.05, _ATP_PRIOR)   # would exceed 1.0
    clamped = ctx.clamp_serve(raw)
    assert clamped == pytest.approx(ctx.SERVE_BAND[1])
    assert ctx.SERVE_BAND[0] <= clamped <= ctx.SERVE_BAND[1]


def test_barnett_clarke_symmetric():
    # Identical player profiles -> both serve-point-wins are equal.
    prof = _profile(0.66, 0.34, 0.09, 0.03)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                   tour="atp", seed=1, n=_N)
    assert built.pA_serve == pytest.approx(built.pB_serve, abs=1e-9)


# ---------------------------------------------------------------------------
# Efron-Morris / James-Stein shrinkage
# ---------------------------------------------------------------------------


def test_shrinkage_small_sample_pulls_toward_prior():
    prior = _ATP_PRIOR["serve"]      # 0.64
    obs = 0.75
    small = ctx.shrink_rate(obs, 2, prior, ctx.K_SERVE)
    large = ctx.shrink_rate(obs, 60, prior, ctx.K_SERVE)
    # tiny sample sits closer to the prior; a big sample sits closer to the obs.
    assert abs(small - prior) < abs(small - obs)
    assert abs(large - obs) < abs(large - prior)
    assert small < large   # both between prior(0.64) and obs(0.75), small nearer prior


def test_shrinkage_missing_obs_is_prior():
    assert ctx.shrink_rate(None, 40, _ATP_PRIOR["serve"], ctx.K_SERVE) == _ATP_PRIOR["serve"]


# ---------------------------------------------------------------------------
# Surface weighting (ATP scaled; WTA neutral in v1 -- GATE #6)
# ---------------------------------------------------------------------------


def test_surface_atp_clay_below_hard_grass_above():
    assert ctx.surface_ace_mult("Hard", "atp") == pytest.approx(1.0)
    assert ctx.surface_ace_mult("Clay", "atp") < 1.0
    assert ctx.surface_ace_mult("Grass", "atp") > 1.0


def test_surface_wta_neutral_v1():
    for surf in ("Clay", "Grass", "Hard"):
        assert ctx.surface_ace_mult(surf, "wta") == pytest.approx(1.0)


def test_surface_lowers_ace_rate_on_clay_vs_hard():
    prof = _profile(0.64, 0.36, 0.09, 0.03)
    hard = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                  tour="atp", seed=2, n=_N)
    clay = tennis.build_match_sim(prof, prof, "Clay", 3, elo_anchor=0.5,
                                  tour="atp", seed=2, n=_N)
    assert clay.ace_A < hard.ace_A


# ---------------------------------------------------------------------------
# Elo-anchor re-centering (the key bit)
# ---------------------------------------------------------------------------


def test_anchor_recenter_hits_blended_target():
    # Equal Barnett-Clarke serves -> p_bc ~ 0.5; a favorite Elo shifts the
    # logit-blended target up; the re-centered serves reproduce that target.
    pA, pB = 0.62, 0.62
    p_elo = 0.80
    pA_new, pB_new, p_bc, p_target, delta = ctx.anchor_recenter(pA, pB, 3, p_elo)
    assert p_bc == pytest.approx(0.5, abs=0.02)
    # target is a logit blend -> strictly between p_bc and p_elo.
    assert p_bc < p_target < p_elo
    # re-centered serves reproduce the target match-win (within solver tol).
    got = match_win_prob(set_win_prob(pA_new, pB_new), 3)
    assert got == pytest.approx(p_target, abs=1e-3)
    assert delta > 0                       # favor flows to A
    assert pA_new > pA and pB_new < pB     # symmetric logit shift


def test_anchor_recenter_neutral_zero_shift():
    # Equal players + a 50/50 Elo -> nothing to move; delta ~ 0.
    pA, pB = 0.62, 0.62
    pA_new, pB_new, p_bc, p_target, delta = ctx.anchor_recenter(pA, pB, 3, 0.5)
    assert p_target == pytest.approx(0.5, abs=1e-3)
    assert delta == pytest.approx(0.0, abs=1e-3)
    assert pA_new == pytest.approx(pA, abs=1e-3)
    assert pB_new == pytest.approx(pB, abs=1e-3)


def test_build_match_sim_match_win_matches_target():
    # The once-per-match sim's closed-form match-win equals the anchor target.
    prof_a = _profile(0.68, 0.38, 0.10, 0.025)
    prof_b = _profile(0.60, 0.32, 0.05, 0.05)
    built = tennis.build_match_sim(prof_a, prof_b, "Hard", 3, elo_anchor=0.75,
                                   tour="atp", seed=7, n=_N)
    assert built.anchored is True
    assert built.sim.match_win_prob == pytest.approx(built.p_target, abs=2e-3)


def test_build_match_sim_no_anchor_flags_gap():
    prof = _profile(0.64, 0.36, 0.08, 0.03)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=None,
                                   tour="atp", seed=3, n=_N)
    assert built.anchored is False
    assert built.sim is not None       # still built, just not anchored
    assert any("anchor" in g.lower() for g in built.data_gaps)


def test_build_match_sim_missing_opponent_no_sim():
    prof = _profile(0.64, 0.36, 0.08, 0.03)
    built = tennis.build_match_sim(prof, None, "Hard", 3, elo_anchor=0.6,
                                   tour="atp", seed=3, n=_N)
    assert built.sim is None
    assert any("opponent" in g.lower() for g in built.data_gaps)


# ---------------------------------------------------------------------------
# project() -- reads the PRE-BUILT sim; exact keys; sane values
# ---------------------------------------------------------------------------


def _built_stats(player="A", **kw):
    prof = _profile(0.64, 0.36, 0.08, 0.03)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                   tour="atp", seed=42, n=_N)
    return {"sim": built.sim, "player": player,
            "data_gaps": list(built.data_gaps)}, built


def test_project_returns_exact_keys():
    stats, _ = _built_stats()
    out = tennis.project({"prop_type": "Total Games", "line": 22.5}, stats)
    assert set(out) == {"mu", "prob_over", "variance_class", "data_gaps"}


def test_project_total_games_mu_in_plausible_band():
    stats, _ = _built_stats()
    out = tennis.project({"prop_type": "Total Games", "line": 22.5}, stats)
    # Two ~0.64 servers, Bo3: typical total games ~20-24.
    assert 18.0 < out["mu"] < 28.0
    assert 0.0 <= out["prob_over"] <= 1.0


def test_project_prob_over_monotone_in_line():
    stats, _ = _built_stats()
    probs = [tennis.project({"prop_type": "Total Games", "line": L}, stats)["prob_over"]
             for L in (16.5, 20.5, 22.5, 24.5, 28.5)]
    assert all(a >= b for a, b in zip(probs, probs[1:]))
    assert probs[0] > probs[-1]


def test_project_variance_class_per_family():
    stats, _ = _built_stats()
    for pt in ("Total Games", "Games Won", "Total Sets", "Sets Won"):
        out = tennis.project({"prop_type": pt, "line": 5.5}, stats)
        assert out["variance_class"] == "stable"
    for pt in ("Aces", "Double Faults", "Break Points Won"):
        out = tennis.project({"prop_type": pt, "line": 5.5}, stats)
        assert out["variance_class"] == "volatile"


def test_project_subject_player_respected():
    # Asymmetric matchup -> A's Games Won mean differs from B's.
    prof_a = _profile(0.70, 0.40, 0.10, 0.02)
    prof_b = _profile(0.58, 0.30, 0.04, 0.06)
    built = tennis.build_match_sim(prof_a, prof_b, "Hard", 3, elo_anchor=0.72,
                                   tour="atp", seed=99, n=_N)
    base = {"sim": built.sim, "data_gaps": []}
    mu_a = tennis.project({"prop_type": "Games Won", "line": 8.5},
                          {**base, "player": "A"})["mu"]
    mu_b = tennis.project({"prop_type": "Games Won", "line": 8.5},
                          {**base, "player": "B"})["mu"]
    assert mu_a > mu_b   # the favorite wins more games


def test_project_folds_in_build_data_gaps():
    prof = _profile(0.64, 0.36, 0.08, 0.03)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=None,
                                   tour="atp", seed=3, n=_N)
    stats = {"sim": built.sim, "player": "A", "data_gaps": list(built.data_gaps)}
    out = tennis.project({"prop_type": "Total Games", "line": 22.5}, stats)
    assert any("anchor" in g.lower() for g in out["data_gaps"])


def test_project_fail_soft_missing_sim():
    out = tennis.project({"prop_type": "Total Games", "line": 22.5},
                         {"player": "A"})
    assert out is None


def test_project_not_projectable_returns_none():
    stats, _ = _built_stats()
    assert tennis.project({"prop_type": "Points", "line": 5.5}, stats) is None


def test_project_deterministic():
    s1, _ = _built_stats()
    s2, _ = _built_stats()
    o1 = tennis.project({"prop_type": "Total Games", "line": 22.5}, s1)
    o2 = tennis.project({"prop_type": "Total Games", "line": 22.5}, s2)
    assert o1["mu"] == o2["mu"]
    assert o1["prob_over"] == o2["prob_over"]


# ---------------------------------------------------------------------------
# classify / projectable / stat_key / PROJECTOR wiring
# ---------------------------------------------------------------------------


def test_classify_maps_raw_and_canonical():
    assert tennis.classify("Total Games") == "Total Games"
    assert tennis.classify("games played") == "Total Games"   # raw alias
    assert tennis.classify("aces") == "Aces"
    assert tennis.classify("Points") is None                  # not tennis
    assert tennis.classify("Home Runs") is None


def test_projectable_matches_sources_exactly():
    expected = {"Total Games", "Games Won", "Total Sets", "Sets Won",
                "Aces", "Double Faults", "Break Points Won"}
    assert tennis.PROJECTABLE == expected
    # every canonical string must be one sources.py actually emits (MAJOR-4 trap).
    emitted = set(sources.STAT_ALIASES.values())
    assert tennis.PROJECTABLE <= emitted


def test_stat_key_covers_projectable():
    assert set(tennis.STAT_KEY) == tennis.PROJECTABLE


def test_projector_instance_exported():
    assert isinstance(tennis.PROJECTOR, Projector)
    assert tennis.PROJECTOR.projectable == tennis.PROJECTABLE
    assert tennis.PROJECTOR.classify is tennis.classify
    assert tennis.PROJECTOR.project is tennis.project
    assert tennis.PROJECTOR.stat_key == tennis.STAT_KEY


def test_tennis_registered_as_of_t5():
    # T3 exported PROJECTOR but did NOT register it (would be inert); T5 registers
    # it (lazily, to break the registry<->tennis import cycle) landed together
    # with make_tennis_enricher.
    from edge.projection import registry
    proj = registry.get_projector("tennis")
    assert proj is tennis.PROJECTOR
    assert "tennis" in registry.PROJECTORS   # cached after the get_projector call


# ---------------------------------------------------------------------------
# Audit fixes (post-T3 adversarial audit): surface-on-prior, super-TB anchor,
# invalid-player guard, prior-fallback data_gaps, per-rate effective counts.
# ---------------------------------------------------------------------------


def test_surface_mult_applies_to_prior_not_observation():
    # AUDIT FIX (double-applied surface): the ace observation comes from a
    # surface-gated window, so the multiplier maps only the PRIOR onto the
    # surface. shrunk = (obs*n + prior*mult*k) / (n+k) -- NOT (shrunk)*mult.
    obs, n = 0.05, 30
    prof = _profile(serve=0.64, ret=0.36, ace=obs, df=0.03, n=n)
    built = tennis.build_match_sim(prof, prof, "Clay", 3, elo_anchor=0.5,
                                   seed=3, n=200)
    mult = ctx.ATP_SURFACE_ACE_MULT["clay"]
    expected = (obs * n + _ATP_PRIOR["ace"] * mult * ctx.K_ACE) / (n + ctx.K_ACE)
    assert built.ace_A == pytest.approx(expected, abs=1e-12)
    # The old (buggy) post-multiply value is measurably different.
    old = ((obs * n + _ATP_PRIOR["ace"] * ctx.K_ACE) / (n + ctx.K_ACE)) * mult
    assert abs(built.ace_A - old) > 0.005


def test_anchor_recenter_respects_super_tiebreak_final():
    # AUDIT FIX: the anchor must solve delta against the SAME deciding-set
    # treatment the sim prices. With the slam flag on, the anchored sim's
    # closed-form match-win must still hit p_target.
    prof_a = _profile(serve=0.70, ret=0.38, ace=0.09, df=0.03, n=40)
    prof_b = _profile(serve=0.60, ret=0.34, ace=0.05, df=0.04, n=40)
    built = tennis.build_match_sim(prof_a, prof_b, "Hard", 3, elo_anchor=0.85,
                                   seed=7, n=200, super_tiebreak_final=True)
    assert built.anchored is True
    assert built.sim.match_win_prob == pytest.approx(built.p_target, abs=2e-3)


def test_project_invalid_player_raises():
    # AUDIT FIX: a wrong subject marker is an enricher BUG -- silently pricing
    # side A for a B prop is the worst outcome. Same contract as
    # tennis_sim.prob_over.
    prof = _profile(serve=0.64, ret=0.36, ace=0.07, df=0.03)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                   seed=11, n=200)
    prop = {"prop_type": "Games Won", "line": 11.5}
    for bad in ("b", "B ", "Sinner", None, 1):
        with pytest.raises(ValueError):
            tennis.project(prop, {"sim": built.sim, "player": bad})


def test_build_match_sim_flags_prior_fallback_profiles():
    # AUDIT FIX: an empty-pool profile (all rates None, n 0) prices at the pure
    # tour prior -- that MUST be visible in data_gaps, not indistinguishable
    # from a data-rich price.
    empty = {"serve_point_win": None, "return_point_win": None,
             "ace_rate": None, "df_rate": None, "n_matches": 0}
    rich = _profile(serve=0.66, ret=0.37, ace=0.08, df=0.03, n=40)
    built = tennis.build_match_sim(empty, rich, "Hard", 3, elo_anchor=0.5,
                                   seed=13, n=200)
    assert any("tour prior" in g for g in built.data_gaps)
    # And a fully-specified pair emits no prior-fallback gap.
    built_rich = tennis.build_match_sim(rich, rich, "Hard", 3, elo_anchor=0.5,
                                        seed=13, n=200)
    assert not any("tour prior" in g for g in built_rich.data_gaps)


def test_build_match_sim_uses_per_rate_effective_counts():
    # AUDIT FIX: rolling_rates' n_matches counts stat-less rows; the shrink
    # must weight each rate by its own effective count when supplied.
    prof_sparse = {"serve_point_win": 0.70, "return_point_win": 0.38,
                   "ace_rate": 0.12, "df_rate": 0.03,
                   "n_matches": 10, "n_serve": 2, "n_return": 2,
                   "n_ace": 2, "n_df": 2}
    opp = _profile(serve=0.64, ret=0.36, ace=0.07, df=0.03, n=40)
    built = tennis.build_match_sim(prof_sparse, opp, "Hard", 3, elo_anchor=None,
                                   seed=17, n=200)
    # ace shrunk with n=2 (heavy pull to prior), not n=10.
    expected = (0.12 * 2 + _ATP_PRIOR["ace"] * ctx.K_ACE) / (2 + ctx.K_ACE)
    assert built.ace_A == pytest.approx(expected, abs=1e-12)


def test_build_match_sim_surfaces_sim_clamped_as_data_gap(monkeypatch):
    # AUDIT FIX: when the sim clamps a degenerate ace/DF rate (sim.clamped),
    # the degradation must surface in the designed data_gaps channel -- T5
    # reads gaps, not sim internals. Force the flag deterministically (the
    # physical trigger needs an extreme anchor + max-band DF, which the
    # model's own clamps make hard to reach -- that unreachability is fine,
    # the wiring is what's under test).
    prof = _profile(serve=0.64, ret=0.36, ace=0.07, df=0.03)
    real = tennis.tennis_sim.simulate_match

    def force_clamped(*args, **kwargs):
        sim = real(*args, **kwargs)
        sim.clamped = True
        return sim

    monkeypatch.setattr(tennis.tennis_sim, "simulate_match", force_clamped)
    built = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                   seed=19, n=100)
    assert any("clamped" in g for g in built.data_gaps)
    # And an unclamped sim emits no such gap.
    monkeypatch.setattr(tennis.tennis_sim, "simulate_match", real)
    clean = tennis.build_match_sim(prof, prof, "Hard", 3, elo_anchor=0.5,
                                   seed=19, n=100)
    assert not any("clamped" in g for g in clean.data_gaps)
