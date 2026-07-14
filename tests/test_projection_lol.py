"""LoL v1 per-player kill/assist projection model (spec 2026-07-14, §4.3 + §9).
The math is transcribed faithfully from the REVISED spec (the Opus red-team
resolutions), and these tests pin: the TeamKillEnv REPLACE formula (NOT scaled
by CKPM), the near-Poisson Kills (Map 1) dispersion read from lines.DISPERSION,
the analytic-NB c_sum combine for Kills (Maps 1-2) (c_sum > per-map c when
rho>0), the UNDER-dispersed Binomial assists path (var < mean, never count/NB),
the exact canonical projectable strings, and the fail-soft-to-neutral +
data_gaps contract on missing series/team inputs."""
import math

import pytest

from edge.devig_series import map_win_prob_from_series
from edge.intake import variance_class
from edge.lines import DEFAULT_DISPERSION, DISPERSION
from edge.projection import binom, count, lol
from edge.projection import lol_context as ctx
from edge.projection.registry import get_projector


# --- a clean, fully hand-computable stats dict -------------------------------
# team_KPW/KPL == league constants -> shrink is a fixed point (any team_maps);
# player share obs == role prior -> shrink is a fixed point (any n_maps);
# p_win_map supplied directly == 0.5 -> TeamKillEnv = 0.5*22.2 + 0.5*10.9 = 16.55.
def _stats(**over):
    base = {
        "role": "mid",
        "player_kshare_obs": ctx.ROLE_PRIORS_KILL["mid"],   # .246
        "player_ashare_obs": ctx.ROLE_PRIORS_ASSIST["mid"],  # .171
        "n_maps": 20,
        "team_KPW": ctx.KPW,   # 22.2 -> shrinks to itself
        "team_KPL": ctx.KPL,   # 10.9 -> shrinks to itself
        "team_maps": 12,
        "p_win_map": 0.5,
        "series_p": None,
        "best_of": None,
        "team_kills_est": None,
    }
    base.update(over)
    return base


_TKE_NEUTRAL = 0.5 * ctx.KPW + 0.5 * ctx.KPL   # 16.55


# --- TeamKillEnv is the REPLACE formula, not scaled by any CKPM ---------------
def test_team_kill_env_is_replace_formula():
    # p*KPW + (1-p)*KPL exactly -- a convex blend of the two per-map constants,
    # NO per-minute CKPM factor anywhere (spec §4.3 / MAJOR 6).
    assert ctx.team_kill_env(0.5, 22.2, 10.9) == pytest.approx(16.55)
    assert ctx.team_kill_env(1.0, 22.2, 10.9) == pytest.approx(22.2)
    assert ctx.team_kill_env(0.0, 22.2, 10.9) == pytest.approx(10.9)


def test_kills_map1_mu_matches_hand_computation():
    # kshare = .246 (obs==prior), TeamKillEnv = 16.55 -> mu = 16.55*.246 = 4.0713.
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       _stats())
    assert res["mu"] == pytest.approx(_TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"])
    assert res["mu"] == pytest.approx(4.0713)


def test_kills_map1_prices_through_near_poisson_dispersion():
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       _stats())
    c = DISPERSION.get("Kills (Map 1)", DEFAULT_DISPERSION)
    # conservative near-Poisson prior, NOT the gated heteroscedastic vm(mu).
    assert 1.0 <= c <= 1.15
    assert res["prob_over"] == count.prob_over(4.5, res["mu"], c)


# --- Kills (Maps 1-2): analytic NB combine (c_sum from per-map c + rho) -------
def test_kills_maps12_mu_is_two_map_sum():
    res = get_projector("lol").project({"prop_type": "Kills (Maps 1-2)", "line": 8.5},
                                       _stats())
    mu_map = _TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"]
    assert res["mu"] == pytest.approx(2.0 * mu_map)


def test_kills_maps12_uses_csum_combine_and_csum_exceeds_per_map_c():
    line = 8.5
    res = get_projector("lol").project({"prop_type": "Kills (Maps 1-2)", "line": line},
                                       _stats())
    mu_map = _TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"]
    c_map = DISPERSION.get("Kills (Maps 1-2)", DEFAULT_DISPERSION)
    c_sum = ctx.combine_dispersion(mu_map, mu_map, c_map, ctx.RHO)
    # correlated sum widens the tail: c_sum = c_map*sqrt(1+rho) > c_map for rho>0.
    assert ctx.RHO > 0.0
    assert c_sum > c_map
    assert c_sum == pytest.approx(c_map * math.sqrt(1.0 + ctx.RHO))
    assert res["prob_over"] == count.prob_over(line, 2.0 * mu_map, c_sum)


def test_rho_in_calibrated_range():
    assert 0.26 <= ctx.RHO <= 0.32


# --- Assists (Maps 1-2): UNDER-dispersed Binomial, never count/NB ------------
def test_assists_mu_and_n_match_hand_computation():
    # sup: A/K=2.14, ashare=.312 (obs==prior). team assists over 2 maps =
    # 2 * 16.55 * 2.14 = 70.834 -> round 71; mu = 71*.312 = 22.152.
    stats = _stats(role="sup", player_ashare_obs=ctx.ROLE_PRIORS_ASSIST["sup"],
                   player_kshare_obs=ctx.ROLE_PRIORS_KILL["sup"])
    res = get_projector("lol").project({"prop_type": "Assists (Maps 1-2)", "line": 21.5},
                                       stats)
    n = round(2.0 * _TKE_NEUTRAL * ctx.AK)
    assert n == 71
    assert res["mu"] == pytest.approx(binom.mean(n, 0.312))
    assert res["mu"] == pytest.approx(22.152)
    assert res["prob_over"] == binom.prob_over(21.5, n, 0.312)


def test_assists_is_under_dispersed_var_below_mean():
    stats = _stats(role="sup", player_ashare_obs=ctx.ROLE_PRIORS_ASSIST["sup"])
    res = get_projector("lol").project({"prop_type": "Assists (Maps 1-2)", "line": 21.5},
                                       stats)
    n = round(2.0 * _TKE_NEUTRAL * ctx.AK)
    p = 0.312
    assert binom.var(n, p) < binom.mean(n, p)      # var/mean = 1-p < 1
    assert res["mu"] == pytest.approx(binom.mean(n, p))


def test_assists_never_routes_through_count_or_nb(monkeypatch):
    # count.prob_over is the Poisson/NB family (floors c<=1 to Poisson); the
    # assists path must never touch it -- if it does, this blows up.
    def _boom(*a, **k):
        raise AssertionError("assists must NOT call count.prob_over (Poisson/NB)")
    monkeypatch.setattr(lol.count, "prob_over", _boom)
    stats = _stats(role="sup", player_ashare_obs=ctx.ROLE_PRIORS_ASSIST["sup"])
    res = get_projector("lol").project({"prop_type": "Assists (Maps 1-2)", "line": 21.5},
                                       stats)
    assert 0.0 <= res["prob_over"] <= 1.0


# --- series -> map win-prob devig integration --------------------------------
def test_series_p_devig_feeds_team_kill_env():
    # Bo3 series_p 0.648 inverts to map_p 0.6 (see test_devig_series); with league
    # KPW/KPL this must reproduce TeamKillEnv = 0.6*22.2 + 0.4*10.9.
    stats = _stats(p_win_map=None, series_p=0.648, best_of=3)
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       stats)
    p = map_win_prob_from_series(0.648, 3)
    tke = ctx.team_kill_env(p, ctx.KPW, ctx.KPL)
    assert res["mu"] == pytest.approx(tke * ctx.ROLE_PRIORS_KILL["mid"])
    assert not res["data_gaps"]   # everything supplied -> no gaps


# --- state-dependent bot/jungle share ----------------------------------------
def test_state_dependent_bot_share_only_with_team_kills_est():
    # tk=20 -> kshare_bot = min(.30, .26+.004*10) = .30 (vs flat prior .286).
    assert ctx.kill_share_prior("bot", 20.0) == pytest.approx(0.30)
    assert ctx.kill_share_prior("bot", None) == pytest.approx(ctx.ROLE_PRIORS_KILL["bot"])
    # jungle correspondingly falls .248 -> .224 across the same tk range.
    assert ctx.kill_share_prior("jng", 10.0) == pytest.approx(0.248)
    assert ctx.kill_share_prior("jng", 20.0) == pytest.approx(0.224)


# --- fail-soft: missing series_p / team data -> neutral + data_gaps ----------
def test_missing_series_and_price_runs_neutral_and_flags_gap():
    stats = _stats(p_win_map=None, series_p=None, best_of=None)
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       stats)
    # neutral p_win_map 0.5 -> TeamKillEnv 16.55 -> mu unchanged from the base case.
    assert res["mu"] == pytest.approx(_TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"])
    assert res["data_gaps"]
    assert any("series" in g.lower() or "price" in g.lower() for g in res["data_gaps"])


def test_missing_team_data_falls_back_to_league_constants_with_gap():
    stats = _stats(team_KPW=None, team_KPL=None, team_maps=0)
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       stats)
    # league constants -> identical TeamKillEnv to the base case, plus gaps.
    assert res["mu"] == pytest.approx(_TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"])
    assert res["data_gaps"]
    assert any("league" in g.lower() for g in res["data_gaps"])


def test_playall_best_of_is_not_invertible_and_fails_soft():
    # best_of=2 is a playAll format (not a best-of) -> no devig, neutral + gap,
    # never a crash from devig_series raising ValueError.
    stats = _stats(p_win_map=None, series_p=0.6, best_of=2)
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       stats)
    assert res is not None
    assert res["mu"] == pytest.approx(_TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"])
    assert res["data_gaps"]


# --- player share shrinkage fail-soft ----------------------------------------
def test_missing_player_share_falls_back_to_role_prior_with_gap():
    stats = _stats(player_kshare_obs=None)
    res = get_projector("lol").project({"prop_type": "Kills (Map 1)", "line": 4.5},
                                       stats)
    # role prior .246 -> same mu, plus a gap.
    assert res["mu"] == pytest.approx(_TKE_NEUTRAL * ctx.ROLE_PRIORS_KILL["mid"])
    assert any("share" in g.lower() for g in res["data_gaps"])


# --- role handling -----------------------------------------------------------
def test_role_aliases_normalize():
    assert ctx.normalize_role("ADC") == "bot"
    assert ctx.normalize_role("Support") == "sup"
    assert ctx.normalize_role("Jungle") == "jng"
    assert ctx.normalize_role("MID") == "mid"
    assert ctx.normalize_role("nonsense") is None


def test_unknown_role_returns_none():
    assert get_projector("lol").project(
        {"prop_type": "Kills (Map 1)", "line": 4.5}, _stats(role="coach")) is None


# --- projector contract ------------------------------------------------------
def test_projectable_is_exactly_the_three_canonical_strings():
    proj = get_projector("lol")
    assert set(proj.projectable) == {
        "Kills (Maps 1-2)", "Kills (Map 1)", "Assists (Maps 1-2)"}


def test_stat_key_holds_internal_names():
    proj = get_projector("lol")
    assert proj.stat_key["Kills (Map 1)"] == "kills"
    assert proj.stat_key["Kills (Maps 1-2)"] == "kills"
    assert proj.stat_key["Assists (Maps 1-2)"] == "assists"


def test_project_returns_expected_dict_shape():
    res = get_projector("lol").project({"prop_type": "Kills (Maps 1-2)", "line": 8.5},
                                       _stats())
    assert {"mu", "prob_over", "variance_class", "data_gaps"}.issubset(res)
    assert isinstance(res["mu"], float)
    assert 0.0 <= res["prob_over"] <= 1.0
    assert res["variance_class"] in ("stable", "medium", "volatile")
    assert isinstance(res["data_gaps"], list)


def test_unprojectable_prop_returns_none():
    assert get_projector("lol").project(
        {"prop_type": "Deaths (Maps 1-2)", "line": 3.5}, _stats()) is None


def test_classify_maps_families():
    proj = get_projector("lol")
    assert proj.classify("Kills (Map 1)") == "kills"
    assert proj.classify("Kills (Maps 1-2)") == "kills"
    assert proj.classify("Assists (Maps 1-2)") == "assists"


# --- variance classes registered ---------------------------------------------
def test_variance_classes_registered_for_lol():
    assert variance_class("Kills (Maps 1-2)", "lol") in ("stable", "medium", "volatile")
    assert variance_class("Kills (Map 1)", "lol") in ("stable", "medium", "volatile")
    assert variance_class("Assists (Maps 1-2)", "lol") in ("stable", "medium", "volatile")
