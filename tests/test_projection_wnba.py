"""WNBA v1 projection model (spec Sec 4.2.2). The math is transcribed faithfully
from the spec; these tests pin every clamp, the fail-soft-to-neutral + data_gaps
contract, the NB (not Poisson) Points path, and the combo/Fantasy-Score routing
through the Monte-Carlo scorer."""
import math

import pytest

from edge.data.wnba import reduce_season_games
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


# --- E[min]: recent-window re-projection (stale-mu fix) ----------------------
def test_expected_minutes_recent_window_riser_lifts_toward_recent():
    # Riser: recent 28, season 16, many games. E[min] = shrink(recent, recent_n,
    # prior=season, pseudo) -> between season and recent, leaning recent; and
    # strictly above the pre-fix whole-season path.
    e = ctx.expected_minutes(16.0, 40, recent_min_mean=28.0, recent_games=5)
    assert e == pytest.approx((28.0 * 5 + 16.0 * 2) / (5 + 2))   # 24.571...
    season_only = ctx.expected_minutes(16.0, 40)
    assert e > season_only + 5.0


def test_expected_minutes_recent_window_stable_role_unchanged():
    # Stable role: recent == season -> shrink is a no-op (obs == prior), so
    # E[min] equals the season mean exactly regardless of window size.
    e = ctx.expected_minutes(22.0, 30, recent_min_mean=22.0, recent_games=5)
    assert e == pytest.approx(22.0)


def test_expected_minutes_recent_window_small_window_leans_season():
    # A 1-game window barely moves off the season prior (pseudo=2 dominates n=1).
    e = ctx.expected_minutes(16.0, 40, recent_min_mean=28.0, recent_games=1)
    assert e == pytest.approx((28.0 * 1 + 16.0 * 2) / (1 + 2))   # 20.0
    # closer to season (16) than to recent (28)
    assert abs(e - 16.0) < abs(e - 28.0)


def test_expected_minutes_none_recent_is_byte_identical_to_season_path():
    # No recent signal -> exactly the original whole-season shrink (pre-fix).
    for margin in (None, -5.0, -25.0, 40.0):
        assert ctx.expected_minutes(18.0, 12, proj_margin=margin,
                                    recent_min_mean=None, recent_games=0) == \
            ctx.expected_minutes(18.0, 12, proj_margin=margin)


def test_expected_minutes_recent_window_still_takes_blowout_haircut():
    base = ctx.expected_minutes(16.0, 40, recent_min_mean=28.0, recent_games=5,
                                proj_margin=None)
    e = ctx.expected_minutes(16.0, 40, recent_min_mean=28.0, recent_games=5,
                             proj_margin=-25.0)    # 0.20*(25-10)=3.0
    assert abs(base - e - 3.0) < 1e-9


def test_expected_minutes_explicit_starter_override_beats_recent_window():
    # When starter_mean_min IS supplied, the explicit starter re-projection wins
    # over the recent window (recent is the default only when starter_mean_min
    # is None). Matches the original starter path: shrink toward the role prior.
    e = ctx.expected_minutes(16.0, 40, starter_promotion=True,
                             starter_mean_min=32.0,
                             recent_min_mean=28.0, recent_games=5)
    assert e == pytest.approx(ctx.shrink(32.0, 40, ctx.MIN_ROLE_PRIOR,
                                         ctx.MIN_PSEUDO_GAMES))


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


# --- Step 0 repro: stale whole-season minutes -> phantom UNDER for a role-riser
def test_role_riser_recent_window_lifts_minutes_and_mu():
    """Rae Burrell-like regression (stale-mu root cause): a bench player early in
    the season (low minutes) who has recently moved into a starter role (high
    minutes) with a STABLE per-minute scoring rate. The old whole-season minutes
    average stays stale-low, manufacturing a phantom UNDER; the recent-window
    re-projection must lift E[min] (and mu) toward the current ~28-min role so a
    line set for that role is NOT priced as an under.

    recent_min_mean/recent_games are computed inline here (rather than via
    edge.data.wnba.recent_minutes) so the repro runs and fails MEANINGFULLY on
    pre-fix code -- it must show mu ~= the stale season blend, not an ImportError."""
    games = ([{"points": 5, "minutes": 10.0} for _ in range(10)]
             + [{"points": 14, "minutes": 28.0} for _ in range(5)])
    rates = reduce_season_games(games)
    recent_games = 5
    recent_min_mean = sum(g["minutes"] for g in games[-recent_games:]) / recent_games

    stats = {"rates": rates,
             "recent_min_mean": recent_min_mean, "recent_games": recent_games,
             "implied_team_total": None, "proj_margin": None, "opp_drtg": None,
             "teammates_out": 0, "starter_promotion": False}
    res = get_projector("wnba").project({"prop_type": "Points", "line": 10.5}, stats)

    pts = rates["points"]
    rate = ctx.shrink_rate(pts["count"], pts["minutes_played"],
                           ctx.PER_MIN_PRIOR["points"], ctx.K_STAT["points"])
    season_min_mean = pts["minutes_played"] / pts["games"]

    # stale (pre-fix) minutes: whole-season average shrunk to the neutral role
    # prior -> a low mu -> phantom under.
    stale_mu = rate * ctx.shrink(season_min_mean, pts["games"],
                                 ctx.MIN_ROLE_PRIOR, ctx.MIN_PSEUDO_GAMES)
    # fixed minutes: recent window is the observation, the season mean the prior.
    fixed_mu = rate * ctx.shrink(recent_min_mean, recent_games,
                                 season_min_mean, ctx.MIN_PSEUDO_GAMES)

    assert res["mu"] == pytest.approx(fixed_mu, rel=1e-9)
    assert res["mu"] > stale_mu + 2.0     # materially higher than the stale blend
    assert res["prob_over"] > 0.5         # a line set for the current role is NOT an under


# --- variance classes registered ---------------------------------------------
def test_variance_classes_registered_for_wnba():
    assert variance_class("Points", "wnba") == "stable"
    assert variance_class("3-Pointers Made", "wnba") == "volatile"
    # a WNBA prop with no explicit bucket still falls through to the medium default
    assert variance_class("Assists", "wnba") in ("stable", "medium", "volatile")
