"""The Airtable Metadata-API provisioning helpers are gone with the Airtable retirement
(spec 2026-07-14-the-edge-pickstore-supabase-migration-design.md — Postgres columns are
created once by migrations/0001_pickstore.sql). What survives in edge/app_enums is the
application-owned Key-Factors vocabulary the skill doc references and scorecard slices by.
These tests pin that vocabulary (an accidental rename orphans logged-pick history)."""
from edge import app_enums


def test_mlb_key_factors_are_the_fixed_twelve():
    assert app_enums.MLB_KEY_FACTORS == (
        "platoon", "park", "weather", "opp-pitcher", "opp-lineup-k", "recent-form",
        "lineup-spot", "rest-workload", "bullpen", "market-signal", "injury-news",
        "umpire")


def test_per_league_additive_tags_are_present_and_disjoint_from_mlb():
    assert app_enums.WNBA_KEY_FACTORS == ("teammate-out", "minutes", "blowout-spread")
    assert app_enums.LOL_KEY_FACTORS == ("kill-share", "kill-environment", "series-format")
    assert app_enums.CS2_KEY_FACTORS == ("kpr-tilt", "hs-role", "bo-format")
    assert app_enums.TENNIS_KEY_FACTORS == ("surface-speed", "elo-anchor", "retirement-risk")
    mlb = set(app_enums.MLB_KEY_FACTORS)
    for league in (app_enums.WNBA_KEY_FACTORS, app_enums.LOL_KEY_FACTORS,
                   app_enums.CS2_KEY_FACTORS, app_enums.TENNIS_KEY_FACTORS):
        assert mlb.isdisjoint(league)


def test_provisioning_helpers_are_removed():
    # The schema-provisioning surface is intentionally gone (no per-run Metadata API).
    for gone in ("ensure_options", "ensure_wnba_enums", "ensure_lol_enums",
                 "ensure_cs2_enums", "ensure_tennis_enums"):
        assert not hasattr(app_enums, gone)
