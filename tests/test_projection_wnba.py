"""WNBA v1 projection model (spec Sec 4.2.2). The math is transcribed faithfully
from the spec; these tests pin every clamp, the fail-soft-to-neutral + data_gaps
contract, the NB (not Poisson) Points path, and the combo/Fantasy-Score routing
through the Monte-Carlo scorer."""
import math

import pytest

from edge.intake import variance_class
from edge.lines import dispersion_c
from edge.projection import count, wnba
from edge.projection import wnba_context as ctx
from edge.projection.registry import get_projector
from edge.stats import poisson_prob_over


# --- a known player: 10 games, 300 minutes, clean round counts ---------------
def _rates(minutes_played=300.0, games=10):
    return {
        "points": {"count": 200, "minutes_played": minutes_played, "games": games},
        "rebounds": {"count": 80, "minutes_played": minutes_played, "games": games},
        "assists": {"count": 50, "minutes_played": minutes_played, "games": games},
        "threes": {"count": 20, "minutes_played": minutes_played, "games": games},
        "steals": {"count": 12, "minutes_played": minutes_played, "games": games},
        "blocks": {"count": 6, "minutes_played": minutes_played, "games": games},
        "turnovers": {"count": 25, "minutes_played": minutes_played, "games": games},
        "personalFouls": {"count": 20, "minutes_played": minutes_played, "games": games},
    }


def _stats(**over):
    # implied_team_total at the league average -> env_mult == 1.0 for any alpha;
    # proj_margin within +-10 -> no blowout haircut; opp_drtg absent -> neutral.
    base = {"rates": _rates(), "implied_team_total": ctx.TEAM_AVG_TOTAL,
            "proj_margin": -5.0, "opp_drtg": None, "teammates_out": 0,
            "starter_promotion": False}
    base.update(over)
    return base


# --- pure core assembly (no constant dependence) -----------------------------
def test_project_wnba_stat_is_product_of_min_rate_and_multipliers():
    # mu = E[min] * per-minute rate * PI(multipliers) -- pure arithmetic.
    got = wnba.project_wnba_stat(0.5, 30.0, env_mult=1.1, drtg_mult=0.9,
                                 teammate_mult=1.03)
    assert abs(got - (0.5 * 30.0 * 1.1 * 0.9 * 1.03)) < 1e-12


def test_shrink_rate_matches_formula():
    # rate = (obs + prior*K) / (minutes_played + K)
    got = ctx.shrink_rate(200, 300.0, 0.409, 70)
    assert abs(got - (200 + 0.409 * 70) / (300.0 + 70)) < 1e-12


def test_shrink_rate_zero_minutes_returns_prior():
    assert ctx.shrink_rate(0, 0.0, 0.409, 70) == pytest.approx(0.409)


# --- E[min]: shrink + blowout haircut ----------------------------------------
def test_expected_minutes_no_haircut_within_threshold():
    # |margin| <= 10 -> zero haircut; same as passing no margin at all.
    assert ctx.expected_minutes(30.0, 10, proj_margin=-5.0) == \
        ctx.expected_minutes(30.0, 10, proj_margin=None)


def test_expected_minutes_blowout_haircut_slope():
    base = ctx.expected_minutes(30.0, 10, proj_margin=None)
    e = ctx.expected_minutes(30.0, 10, proj_margin=-25.0)   # 0.20*(25-10)=3.0
    assert abs(base - e - 3.0) < 1e-9


def test_expected_minutes_blowout_haircut_capped_at_3_5():
    base = ctx.expected_minutes(30.0, 10, proj_margin=None)
    e = ctx.expected_minutes(30.0, 10, proj_margin=40.0)    # 0.20*30=6 -> cap 3.5
    assert abs(base - e - 3.5) < 1e-9


# --- clamps ------------------------------------------------------------------
def test_env_mult_neutral_at_league_average():
    assert ctx.env_mult(ctx.TEAM_AVG_TOTAL, 0.9) == 1.0


def test_env_mult_clamped_both_ends():
    assert ctx.env_mult(1e6, 0.9) == ctx.ENV_CLAMP[1]
    assert ctx.env_mult(1.0, 0.9) == ctx.ENV_CLAMP[0]


def test_drtg_factor_clamped_and_neutral_on_missing():
    assert ctx.drtg_factor(None) == 1.0
    assert ctx.drtg_factor(1e6) == ctx.DRTG_CLAMP[1]
    assert ctx.drtg_factor(1.0) == ctx.DRTG_CLAMP[0]


def test_teammate_out_multiplier_caps():
    assert ctx.teammate_out_mult(0) == 1.0
    assert abs(ctx.teammate_out_mult(1) - 1.03) < 1e-12
    assert ctx.teammate_out_mult(2) == ctx.TEAMMATE_CAP   # 1.03^2=1.0609 -> cap
    assert ctx.teammate_out_mult(9) == ctx.TEAMMATE_CAP


# --- full projector: hand-computed mu ----------------------------------------
def test_points_mu_matches_hand_computation():
    stats = _stats()
    res = get_projector("wnba").project({"prop_type": "Points", "line": 17.5}, stats)
    rate = ctx.shrink_rate(200, 300.0, ctx.PER_MIN_PRIOR["points"],
                           ctx.K_STAT["points"])
    e_min = ctx.expected_minutes(30.0, 10, proj_margin=-5.0)
    assert abs(res["mu"] - wnba.project_wnba_stat(rate, e_min)) < 1e-9


def test_points_uses_negative_binomial_not_poisson():
    stats = _stats()
    res = get_projector("wnba").project({"prop_type": "Points", "line": 17.5}, stats)
    c = dispersion_c("Points", "wnba")
    assert c > 1.0
    assert res["prob_over"] == count.prob_over(17.5, res["mu"], c)
    # NB tail must actually diverge from the pure-Poisson price at the same mu.
    assert res["prob_over"] != poisson_prob_over(17.5, res["mu"])


def test_pra_mu_is_sum_of_component_mus_at_neutral_env():
    stats = _stats()
    res = get_projector("wnba").project({"prop_type": "Pts+Rebs+Asts", "line": 40.0},
                                        stats)
    e_min = ctx.expected_minutes(30.0, 10, proj_margin=-5.0)
    expected = sum(
        wnba.project_wnba_stat(
            ctx.shrink_rate(_rates()[sk]["count"], 300.0,
                            ctx.PER_MIN_PRIOR[sk], ctx.K_STAT[sk]), e_min)
        for sk in ("points", "rebounds", "assists"))
    assert abs(res["mu"] - expected) < 1e-9
    assert 0.0 <= res["prob_over"] <= 1.0


# --- fail-soft-to-neutral + data_gaps ----------------------------------------
def test_missing_odds_runs_neutral_env_and_haircut_and_flags_gap():
    stats = _stats(implied_team_total=None, proj_margin=None)
    res = get_projector("wnba").project({"prop_type": "Points", "line": 17.5}, stats)
    rate = ctx.shrink_rate(200, 300.0, ctx.PER_MIN_PRIOR["points"],
                           ctx.K_STAT["points"])
    e_min = ctx.expected_minutes(30.0, 10, proj_margin=None)   # no haircut
    assert abs(res["mu"] - wnba.project_wnba_stat(rate, e_min)) < 1e-9
    assert res["data_gaps"]
    assert any("line" in g.lower() for g in res["data_gaps"])


# --- Fantasy Score: routes through combo, deterministic ----------------------
def test_fantasy_score_routes_through_combo_simulate_over(monkeypatch):
    seen = {}

    def fake_simulate_over(line, components, formula, minutes_dist,
                           c_by_stat=None, n=20000, seed=0):
        seen["line"] = line
        seen["formula"] = dict(formula)
        seen["components"] = dict(components)
        return 0.4242

    monkeypatch.setattr(wnba.combo, "simulate_over", fake_simulate_over)
    res = get_projector("wnba").project({"prop_type": "Fantasy Score", "line": 26.0},
                                        _stats())
    assert res["prob_over"] == 0.4242
    assert seen["formula"] == wnba.FANTASY_FORMULA
    # every scored stat must be supplied as a per-minute rate component
    assert set(wnba.FANTASY_FORMULA).issubset(seen["components"])


def test_fantasy_score_is_deterministic():
    a = get_projector("wnba").project({"prop_type": "Fantasy Score", "line": 26.0},
                                      _stats())
    b = get_projector("wnba").project({"prop_type": "Fantasy Score", "line": 26.0},
                                      _stats())
    assert a["prob_over"] == b["prob_over"]
    assert 0.0 <= a["prob_over"] <= 1.0


# --- expansion K scaling -----------------------------------------------------
def test_expansion_auto_scales_k_for_few_games():
    # < 10 games auto-triggers K * EXPANSION_K_MULT, pulling the rate toward prior.
    stats = {"rates": _rates(minutes_played=150.0, games=5),
             "implied_team_total": ctx.TEAM_AVG_TOTAL, "proj_margin": None}
    res = get_projector("wnba").project({"prop_type": "Points", "line": 15.0}, stats)
    k_exp = ctx.K_STAT["points"] * ctx.EXPANSION_K_MULT
    rate = ctx.shrink_rate(200, 150.0, ctx.PER_MIN_PRIOR["points"], k_exp)
    e_min = ctx.expected_minutes(30.0, 5, proj_margin=None)
    assert abs(res["mu"] - wnba.project_wnba_stat(rate, e_min)) < 1e-9


# --- projector contract ------------------------------------------------------
def test_projector_shape_and_registration():
    proj = get_projector("wnba")
    assert proj is not None
    res = proj.project({"prop_type": "Points", "line": 17.5}, _stats())
    assert {"mu", "prob_over", "variance_class"}.issubset(res)
    assert isinstance(res["mu"], float)
    assert 0.0 <= res["prob_over"] <= 1.0
    assert res["variance_class"] in ("stable", "medium", "volatile")
    for p in ("Points", "Rebounds", "Assists", "3-Pointers Made",
              "Pts+Rebs+Asts", "Pts+Rebs", "Pts+Asts", "Rebs+Asts", "Fantasy Score"):
        assert p in proj.projectable
    assert proj.stat_key["Points"] == "points"
    assert proj.stat_key["3-Pointers Made"] == "threes"


def test_unprojectable_prop_returns_none():
    assert get_projector("wnba").project(
        {"prop_type": "Double Doubles", "line": 0.5}, _stats()) is None


def test_no_rate_data_returns_none():
    assert get_projector("wnba").project(
        {"prop_type": "Points", "line": 17.5}, {"rates": {}}) is None


# --- variance classes registered ---------------------------------------------
def test_variance_classes_registered_for_wnba():
    assert variance_class("Points", "wnba") == "stable"
    assert variance_class("3-Pointers Made", "wnba") == "volatile"
    # a WNBA prop with no explicit bucket still falls through to the medium default
    assert variance_class("Assists", "wnba") in ("stable", "medium", "volatile")
