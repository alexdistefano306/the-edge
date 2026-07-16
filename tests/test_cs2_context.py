"""CS2 league constants + shrinkage/clamp/tilt helpers (research: docs/research/
2026-07-12-projection-predictors-addendum.md, CS2 section). Mirrors
lol_context's discipline -- every rate is shrunk toward a prior by sample size
and clamped, a missing input fails soft to a neutral value, and the analytic-NB
two-map combine is identical math to LoL's. Pure/stdlib, no network."""
import math

import pytest

from edge.projection import cs2_context as ctx


# --- role normalization ------------------------------------------------------
def test_role_aliases_normalize():
    assert ctx.normalize_role("AWP") == "awp"
    assert ctx.normalize_role("AWPer") == "awp"
    assert ctx.normalize_role("sniper") == "awp"
    assert ctx.normalize_role("IGL") == "igl"
    assert ctx.normalize_role("in-game leader") == "igl"
    assert ctx.normalize_role("rifler") == "rifler"
    assert ctx.normalize_role("entry") == "rifler"
    assert ctx.normalize_role("support") == "rifler"


def test_unknown_role_normalizes_to_none():
    # unlike LoL (unknown role -> not projectable), CS2 keeps the row and falls
    # back to a NEUTRAL prior -- normalize still returns None so the projector
    # can detect "role unknown" and flag a data_gap.
    assert ctx.normalize_role("coach") is None
    assert ctx.normalize_role(None) is None


# --- KPR prior selection -----------------------------------------------------
def test_kpr_prior_by_role_matches_addendum():
    # addendum: 0.68 rifler / 0.63 AWP / 0.60 IGL.
    assert ctx.kpr_prior("rifler") == pytest.approx(0.68)
    assert ctx.kpr_prior("awp") == pytest.approx(0.63)
    assert ctx.kpr_prior("igl") == pytest.approx(0.60)


def test_kpr_prior_unknown_role_is_neutral_league():
    # HLTV published average KPR 0.679 -- the neutral fallback for unknown role.
    assert ctx.kpr_prior(None) == pytest.approx(ctx.NEUTRAL_KPR)
    assert 0.67 <= ctx.NEUTRAL_KPR <= 0.70


# --- hs_share prior selection ------------------------------------------------
def test_hs_prior_awp_far_below_rifler():
    # the AWP flag is the single biggest hs_share discriminator (addendum):
    # riflers high (~0.45-0.50), AWPers low (~0.30).
    assert ctx.hs_prior("awp") < ctx.hs_prior("rifler")
    assert 0.25 <= ctx.hs_prior("awp") <= 0.42
    assert 0.45 <= ctx.hs_prior("rifler") <= 0.58


def test_hs_prior_unknown_role_is_neutral():
    assert ctx.hs_prior(None) == pytest.approx(ctx.NEUTRAL_HS)
    assert 0.42 <= ctx.NEUTRAL_HS <= 0.52


# --- KPR shrinkage in round-space --------------------------------------------
def test_kpr_shrinks_toward_prior_at_low_round_sample():
    prior = ctx.kpr_prior("rifler")   # 0.68
    # a wild 1.20 observed KPR over only 20 rounds barely moves off the prior.
    out = ctx.shrink_kpr(1.20, 20, prior, ctx.k_kpr("rifler"))
    assert abs(out - prior) < abs(1.20 - prior) / 2   # closer to prior than obs


def test_kpr_shrinks_toward_observed_at_high_round_sample():
    prior = ctx.kpr_prior("rifler")
    # the same 1.20 over 3000 rounds is trusted (near obs, pre-clamp).
    out = ctx.shrink_kpr(1.20, 3000, prior, ctx.k_kpr("rifler"))
    assert out > 0.9 * 1.20


def test_kpr_zero_sample_returns_prior():
    prior = ctx.kpr_prior("igl")
    assert ctx.shrink_kpr(0.9, 0, prior, ctx.k_kpr("igl")) == pytest.approx(prior)


def test_awp_shrinks_harder_than_rifler():
    # addendum: use the high end of the K band (~250 rounds) for volatile/AWP.
    assert ctx.k_kpr("awp") > ctx.k_kpr("rifler")


# --- KPR clamp ---------------------------------------------------------------
def test_kpr_clamp_bounds():
    lo, hi = ctx.KPR_CLAMP
    assert ctx.clamp_kpr(5.0) == pytest.approx(hi)
    assert ctx.clamp_kpr(0.01) == pytest.approx(lo)
    assert ctx.clamp_kpr(0.68) == pytest.approx(0.68)


# --- hs_share shrinkage in kill-space + clamp --------------------------------
def test_hs_shrinks_toward_prior_at_low_kill_sample():
    prior = ctx.hs_prior("rifler")
    out = ctx.shrink_hs(0.90, 20, prior, ctx.HS_STRENGTH)
    assert abs(out - prior) < abs(0.90 - prior) / 2


def test_hs_shrinks_toward_observed_at_high_kill_sample():
    prior = ctx.hs_prior("rifler")
    out = ctx.shrink_hs(0.60, 5000, prior, ctx.HS_STRENGTH)
    assert out > 0.9 * 0.60


def test_hs_share_clamped_to_open_unit_interval():
    lo, hi = ctx.HS_SHARE_CLAMP
    assert 0.0 < lo < hi < 1.0
    assert ctx.clamp_hs_share(1.5) == pytest.approx(hi)
    assert ctx.clamp_hs_share(-0.2) == pytest.approx(lo)


# --- win-probability tilt (within-player KPR) --------------------------------
def test_beta_win_in_provisional_range():
    # addendum: beta_win ~0.15-0.25 (PROVISIONAL placeholder range).
    assert 0.15 <= ctx.BETA_WIN <= 0.25


def test_win_tilt_raises_kpr_above_even_and_lowers_below():
    base = 0.68
    assert ctx.kpr_adj(base, 0.5) == pytest.approx(base)          # neutral at even
    assert ctx.kpr_adj(base, 0.70) > base                         # favorite frags more/round
    assert ctx.kpr_adj(base, 0.30) < base                         # underdog fewer/round
    # exact form: base*(1 + beta*(W-0.5))
    assert ctx.kpr_adj(base, 0.70) == pytest.approx(base * (1 + ctx.BETA_WIN * 0.20))


# --- analytic-NB two-map combine (identical math to LoL) ---------------------
def test_rho_is_small_positive_documented_default():
    # no CS2 cross-map corr in the addendum -> small documented default.
    assert 0.0 < ctx.RHO <= 0.25


def test_combine_dispersion_widens_tail_for_positive_rho():
    c_map = 1.40
    mu = 15.7
    c_sum = ctx.combine_dispersion(mu, mu, c_map, ctx.RHO)
    assert c_sum > c_map
    # equal-mean maps: c_sum = c_map*sqrt(1+rho).
    assert c_sum == pytest.approx(c_map * math.sqrt(1.0 + ctx.RHO))


def test_combine_dispersion_degenerate_mu_returns_c_map():
    assert ctx.combine_dispersion(0.0, 0.0, 1.4, ctx.RHO) == pytest.approx(1.4)


# --- compound (over-dispersed) headshot moments ------------------------------
def test_compound_hs_is_over_dispersed_and_mean_is_thinned():
    mu_kills = 31.46
    c_kills = 1.50
    hs_share = 0.49
    e_hs, c_hs = ctx.compound_hs(mu_kills, c_kills, hs_share)
    # E[HS] = mu_kills * hs_share exactly (binomial thinning mean).
    assert e_hs == pytest.approx(mu_kills * hs_share)
    # HS inherits the over-dispersed kills variance -> c_HS > 1 (never Poisson).
    assert c_hs > 1.0
    # reproduce the law-of-total-variance formula exactly.
    var_kills = c_kills * c_kills * mu_kills
    var_hs = hs_share ** 2 * var_kills + mu_kills * hs_share * (1 - hs_share)
    assert c_hs == pytest.approx(math.sqrt(var_hs / e_hs))
