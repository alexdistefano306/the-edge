"""CS2 v1 per-player kill/headshot projection model (research: docs/research/
2026-07-12-projection-predictors-addendum.md, CS2 section). Core identity
kills_map = KPR_adj * E[Rounds](W_map). These tests pin: the mu = KPR*E[R]
assembly (a plausible ~15-22 kills/map at mid W), the within-player win-prob
tilt, the fail-soft-to-neutral W=0.5 + data_gap on a missing series price, the
analytic-NB c_sum combine for Maps-1-2 (c_sum > per-map c), the COMPOUND
over-dispersed headshot path (c_HS > 1, E[HS] = mu_kills*hs_share, priced via
count -- NEVER binom), monotonicity of the headshot line prob, unknown-role
neutral fallback with a gap, and the projector-registry contract."""
import math

import pytest

from edge.devig_series import map_win_prob_from_series
from edge.intake import variance_class
from edge.lines import dispersion_c
from edge.projection import count
from edge.projection import cs2
from edge.projection import cs2_context as ctx
from edge.projection.cs2_rounds import expected_rounds
from edge.projection.registry import get_projector


# --- a clean, fully hand-computable stats dict -------------------------------
# player_kpr_obs == role prior -> shrink is a fixed point (any round sample);
# player_hs_obs == role prior -> shrink is a fixed point (any kill sample);
# p_win_map supplied directly == 0.5 -> no tilt, E[R] at the even-map anchor.
def _stats(**over):
    base = {
        "role": "rifler",
        "player_kpr_obs": ctx.kpr_prior("rifler"),   # 0.68 -> shrinks to itself
        "player_rounds": 300,
        "player_hs_obs": ctx.hs_prior("rifler"),      # 0.49 -> shrinks to itself
        "player_kills_sample": 300,
        "p_win_map": 0.5,
        "series_p": None,
        "best_of": None,
    }
    base.update(over)
    return base


def _proj():
    return get_projector("cs2")


# --- Kills (Map 1): mu = KPR_adj * E[Rounds] ---------------------------------
def test_kills_map1_mu_is_kpr_times_expected_rounds():
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, _stats())
    e_r, _ = expected_rounds(0.5)
    kpr_adj = ctx.kpr_adj(ctx.kpr_prior("rifler"), 0.5)   # == 0.68 at even map
    assert res["mu"] == pytest.approx(kpr_adj * e_r)


def test_kills_map1_mu_lands_in_plausible_band():
    # research: usable W ~0.50-0.88, a real fragger sits ~15-22 kills/map.
    for role in ("rifler", "awp", "igl"):
        res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5},
                              _stats(role=role,
                                     player_kpr_obs=ctx.kpr_prior(role),
                                     player_hs_obs=ctx.hs_prior(role)))
        assert 12.0 <= res["mu"] <= 22.0


def test_kills_map1_prices_through_cs2_dispersion_never_poisson_floored():
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, _stats())
    c = dispersion_c("Kills (Map 1)", "cs2")
    # mildly OVER-dispersed round-conditioned (addendum c ~1.35-1.4), richer than
    # MLB Total Bases (1.376) and strictly > 1 (never Poisson-floored).
    assert 1.35 <= c <= 1.40
    assert c > 1.0
    assert res["prob_over"] == count.prob_over(15.5, res["mu"], c)


# --- within-player win-probability tilt --------------------------------------
def test_win_tilt_raises_kpr_adj_but_offsets_against_rounds():
    # isolate the tilt on KPR_adj (E[R] held) -- favorite frags MORE per round.
    base = ctx.kpr_prior("rifler")
    assert ctx.kpr_adj(base, 0.72) > base
    assert ctx.kpr_adj(base, 0.28) < base
    # and the projector actually applies it: at a fixed direct p_win_map the mu
    # tracks kpr_adj(base, W) * E[R](W).
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5},
                          _stats(p_win_map=0.72))
    e_r, _ = expected_rounds(0.72)
    assert res["mu"] == pytest.approx(ctx.kpr_adj(base, 0.72) * e_r)


# --- Kills (Maps 1-2): analytic NB combine -----------------------------------
def test_kills_maps12_mu_is_two_map_sum():
    res = _proj().project({"prop_type": "Kills (Maps 1-2)", "line": 30.5}, _stats())
    e_r, _ = expected_rounds(0.5)
    mu_map = ctx.kpr_adj(ctx.kpr_prior("rifler"), 0.5) * e_r
    assert res["mu"] == pytest.approx(2.0 * mu_map)


def test_kills_maps12_csum_exceeds_per_map_c():
    line = 30.5
    res = _proj().project({"prop_type": "Kills (Maps 1-2)", "line": line}, _stats())
    e_r, _ = expected_rounds(0.5)
    mu_map = ctx.kpr_adj(ctx.kpr_prior("rifler"), 0.5) * e_r
    c_map = dispersion_c("Kills (Maps 1-2)", "cs2")
    c_sum = ctx.combine_dispersion(mu_map, mu_map, c_map, ctx.RHO)
    assert c_sum > c_map                                    # correlation widens tail
    assert res["prob_over"] == pytest.approx(count.prob_over(line, 2.0 * mu_map, c_sum))


# --- Headshots (Maps 1-2): COMPOUND over-dispersed, priced via count ---------
def test_headshots_are_over_dispersed_and_mean_is_thinned():
    line = 14.5
    res = _proj().project({"prop_type": "Headshots (Maps 1-2)", "line": line}, _stats())
    e_r, _ = expected_rounds(0.5)
    mu_map = ctx.kpr_adj(ctx.kpr_prior("rifler"), 0.5) * e_r
    mu_kills = 2.0 * mu_map
    c_map = dispersion_c("Kills (Maps 1-2)", "cs2")
    c_sum = ctx.combine_dispersion(mu_map, mu_map, c_map, ctx.RHO)
    hs_share = ctx.hs_prior("rifler")
    e_hs, c_hs = ctx.compound_hs(mu_kills, c_sum, hs_share)
    # E[HS] = mu_kills * hs_share exactly.
    assert res["mu"] == pytest.approx(mu_kills * hs_share)
    assert res["mu"] == pytest.approx(e_hs)
    # HS is OVER-dispersed (compound of over-dispersed kills) -> c_HS > 1.
    assert c_hs > 1.0
    # priced through the count (Poisson/NB) family, NOT the under-dispersed binom.
    assert res["prob_over"] == pytest.approx(count.prob_over(line, e_hs, c_hs))


def test_headshots_prob_is_monotonic_in_line():
    lines = [10.5, 12.5, 14.5, 16.5, 20.5]
    ps = [_proj().project({"prop_type": "Headshots (Maps 1-2)", "line": ln}, _stats())["prob_over"]
          for ln in lines]
    for a, b in zip(ps, ps[1:]):
        assert b < a   # strictly decreasing across integer-crossing lines


def test_headshots_do_not_use_the_binom_path(monkeypatch):
    # the under-dispersed Binomial tool (LoL assists) is the WRONG family for the
    # over-dispersed HS compound; the projector must never import/call it. Blow up
    # binom.prob_over and confirm headshots still price fine (via count).
    import edge.projection.binom as binom
    monkeypatch.setattr(binom, "prob_over",
                        lambda *a, **k: (_ for _ in ()).throw(
                            AssertionError("headshots must NOT use binom")))
    res = _proj().project({"prop_type": "Headshots (Maps 1-2)", "line": 14.5}, _stats())
    assert 0.0 <= res["prob_over"] <= 1.0


def test_awp_headshot_mean_below_rifler():
    # same everything but role -> AWP's far-lower hs_share drags E[HS] down.
    rifler = _proj().project({"prop_type": "Headshots (Maps 1-2)", "line": 14.5}, _stats())
    awp = _proj().project({"prop_type": "Headshots (Maps 1-2)", "line": 14.5},
                          _stats(role="awp", player_kpr_obs=ctx.kpr_prior("awp"),
                                 player_hs_obs=ctx.hs_prior("awp")))
    assert awp["mu"] < rifler["mu"]


# --- W_map resolution: series devig + fail-soft neutral ----------------------
def test_series_p_devig_feeds_expected_rounds():
    stats = _stats(p_win_map=None, series_p=0.648, best_of=3)
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, stats)
    w = map_win_prob_from_series(0.648, 3)
    e_r, _ = expected_rounds(w)
    assert res["mu"] == pytest.approx(ctx.kpr_adj(ctx.kpr_prior("rifler"), w) * e_r)
    assert not res["data_gaps"]   # everything supplied -> no gaps


def test_missing_series_runs_neutral_half_and_flags_gap():
    stats = _stats(p_win_map=None, series_p=None, best_of=None)
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, stats)
    e_r, _ = expected_rounds(0.5)   # neutral W=0.5
    assert res["mu"] == pytest.approx(ctx.kpr_prior("rifler") * e_r)
    assert res["data_gaps"]
    assert any("series" in g.lower() or "price" in g.lower() for g in res["data_gaps"])


def test_playall_best_of_fails_soft_not_crash():
    # best_of=2 is a playAll format (not a best-of) -> neutral + gap, never a
    # ValueError bubbling out of devig_series.
    stats = _stats(p_win_map=None, series_p=0.6, best_of=2)
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, stats)
    assert res is not None
    e_r, _ = expected_rounds(0.5)
    assert res["mu"] == pytest.approx(ctx.kpr_prior("rifler") * e_r)
    assert res["data_gaps"]


# --- unknown role: NEUTRAL fallback + gap (NOT None, unlike LoL) -------------
def test_unknown_role_falls_back_to_neutral_prior_with_gap():
    stats = _stats(role="coach", player_kpr_obs=None, player_hs_obs=None)
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, stats)
    assert res is not None                                  # NOT dropped
    e_r, _ = expected_rounds(0.5)
    assert res["mu"] == pytest.approx(ctx.NEUTRAL_KPR * e_r)  # neutral KPR prior
    assert any("role" in g.lower() for g in res["data_gaps"])


def test_missing_kpr_falls_back_to_role_prior_with_gap():
    stats = _stats(player_kpr_obs=None)
    res = _proj().project({"prop_type": "Kills (Map 1)", "line": 15.5}, stats)
    e_r, _ = expected_rounds(0.5)
    assert res["mu"] == pytest.approx(ctx.kpr_prior("rifler") * e_r)
    assert any("kpr" in g.lower() for g in res["data_gaps"])


def test_missing_hs_share_falls_back_to_role_prior_with_gap():
    stats = _stats(player_hs_obs=None)
    res = _proj().project({"prop_type": "Headshots (Maps 1-2)", "line": 14.5}, stats)
    e_r, _ = expected_rounds(0.5)
    mu_kills = 2.0 * ctx.kpr_prior("rifler") * e_r
    assert res["mu"] == pytest.approx(mu_kills * ctx.hs_prior("rifler"))
    assert any("headshot" in g.lower() or "share" in g.lower() for g in res["data_gaps"])


# --- projector-registry contract ---------------------------------------------
def test_projectable_is_the_confirmed_markets():
    assert set(_proj().projectable) == {
        "Kills (Map 1)", "Kills (Maps 1-2)", "Headshots (Maps 1-2)"}


def test_classify_maps_families():
    proj = _proj()
    assert proj.classify("Kills (Map 1)") == "kills"
    assert proj.classify("Kills (Maps 1-2)") == "kills"
    assert proj.classify("Headshots (Maps 1-2)") == "headshots"
    assert proj.classify("Deaths (Maps 1-2)") is None


def test_stat_key_holds_internal_names():
    proj = _proj()
    assert proj.stat_key["Kills (Map 1)"] == "kills"
    assert proj.stat_key["Kills (Maps 1-2)"] == "kills"
    assert proj.stat_key["Headshots (Maps 1-2)"] == "headshots"


def test_project_returns_expected_dict_shape():
    res = _proj().project({"prop_type": "Kills (Maps 1-2)", "line": 30.5}, _stats())
    assert {"mu", "prob_over", "variance_class", "data_gaps"}.issubset(res)
    assert isinstance(res["mu"], float)
    assert 0.0 <= res["prob_over"] <= 1.0
    assert res["variance_class"] in ("stable", "medium", "volatile")
    assert isinstance(res["data_gaps"], list)


def test_unprojectable_prop_returns_none():
    assert _proj().project({"prop_type": "Deaths (Maps 1-2)", "line": 3.5}, _stats()) is None


def test_variance_classes_registered_for_cs2():
    for p in ("Kills (Maps 1-2)", "Kills (Map 1)", "Headshots (Maps 1-2)"):
        assert variance_class(p, "cs2") in ("stable", "medium", "volatile")


def test_cs2_dispersion_does_not_read_lol_c():
    # both leagues use the canonical "Kills (Maps 1-2)"/"Kills (Map 1)" strings;
    # the league-scoped lookup must keep them independent.
    assert dispersion_c("Kills (Map 1)", "cs2") != dispersion_c("Kills (Map 1)", "lol")
