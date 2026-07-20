"""Parser tests for the Thunderpick LoL series-moneyline fetcher. NO browser is
launched here -- only the PURE parsers (`parse_thunderpick_matches`,
`series_win_probs`, `matches_by_team`, `_normalize_team`) are exercised, against
the sample captured live from thunderpick.io on 2026-07-19 (plus a non-LoL
gameId + a market:null match to prove filtering)."""
import json
from pathlib import Path

import pytest

from edge.data import thunderpick as tp

# Full real live payload captured 2026-07-20 (POST {gameIds:[3]} -> data.upcoming)
# via a Cloudflare-cleared browser; committed for a hermetic real-data test.
LIVE_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "thunderpick_lol_live.json"

# Live-captured sample + two rows that MUST be filtered: a non-LoL gameId (CS2 = 1)
# and a LoL match whose market is null (no priceable series moneyline).
FIXTURE = {"data": {"upcoming": [
    {"id": 2367007, "gameId": 3, "bestOf": 3, "name": "LUA Gaming vs UB Alma Mater",
     "teams": {"home": {"id": 40907, "name": "LUA Gaming"},
               "away": {"id": 53878, "name": "UB Alma Mater"}},
     "competition": {"id": 9593, "name": "LES 2026 Summer"},
     "market": {"name": "Match Winner", "type": 0,
                "home": {"name": "LUA Gaming", "odds": 1.13},
                "draw": None,
                "away": {"name": "UB Alma Mater", "odds": 5}}},
    # gameId 1 (CS2) -> filtered out even though it has a valid 2-way market.
    {"id": 9999, "gameId": 1, "bestOf": 3, "name": "CT Side vs T Side",
     "teams": {"home": {"name": "CT Side"}, "away": {"name": "T Side"}},
     "market": {"home": {"odds": 1.5}, "away": {"odds": 2.5}}},
    # LoL but market is null -> skipped (no series moneyline to devig).
    {"id": 8888, "gameId": 3, "bestOf": 5, "name": "Baz vs Qux",
     "teams": {"home": {"name": "Baz"}, "away": {"name": "Qux"}},
     "market": None},
]}}


def test_parse_filters_non_lol_gameid_and_null_market():
    rows = tp.parse_thunderpick_matches(FIXTURE)
    # Only the single LoL match with a real 2-way market survives.
    assert len(rows) == 1
    assert rows[0]["match_id"] == 2367007


def test_parse_strips_names_floats_odds_and_reads_best_of():
    rows = tp.parse_thunderpick_matches(FIXTURE)
    r = rows[0]
    assert r["home_team"] == "LUA Gaming"
    assert r["away_team"] == "UB Alma Mater"
    assert isinstance(r["home_odds"], float) and r["home_odds"] == 1.13
    assert isinstance(r["away_odds"], float) and r["away_odds"] == 5.0
    assert r["best_of"] == 3 and isinstance(r["best_of"], int)
    assert r["competition"] == "LES 2026 Summer"


def test_parse_strips_whitespace_in_team_names():
    payload = {"data": {"upcoming": [
        {"id": 1, "gameId": 3, "bestOf": 3,
         "teams": {"home": {"name": "  Padded Team  "}, "away": {"name": "Other\t"}},
         "market": {"home": {"odds": 2.0}, "away": {"odds": 2.0}}},
    ]}}
    r = tp.parse_thunderpick_matches(payload)[0]
    assert r["home_team"] == "Padded Team"
    assert r["away_team"] == "Other"


def test_parse_skips_missing_side_odds():
    payload = {"data": {"upcoming": [
        {"id": 1, "gameId": 3, "bestOf": 3,
         "teams": {"home": {"name": "A"}, "away": {"name": "B"}},
         "market": {"home": {"odds": 1.5}, "away": {"name": "B"}}},  # away has no odds
    ]}}
    assert tp.parse_thunderpick_matches(payload) == []


def test_parse_accepts_matches_key_fallback_and_json_string():
    payload = {"data": {"matches": [FIXTURE["data"]["upcoming"][0]]}}
    rows = tp.parse_thunderpick_matches(payload)
    assert len(rows) == 1 and rows[0]["match_id"] == 2367007
    # Accepts a raw JSON string too (parity with parse_dk_sportscontent).
    rows2 = tp.parse_thunderpick_matches(json.dumps(FIXTURE))
    assert len(rows2) == 1


def test_parse_empty_payload_returns_empty_list():
    assert tp.parse_thunderpick_matches({}) == []
    assert tp.parse_thunderpick_matches({"data": {}}) == []
    assert tp.parse_thunderpick_matches({"data": {"upcoming": []}}) == []


def test_series_win_probs_sums_to_one_and_favorite_devig():
    p_home, p_away = tp.series_win_probs(1.13, 5.0)
    assert p_home + p_away == pytest.approx(1.0)
    # Hand-calc: (1/1.13) / (1/1.13 + 1/5) = 0.81566...
    assert p_home == pytest.approx(0.81566, abs=1e-4)
    assert p_away == pytest.approx(0.18434, abs=1e-4)
    assert p_home > p_away  # 1.13 is the favorite


def test_series_win_probs_symmetric():
    p_home, p_away = tp.series_win_probs(2.0, 2.0)
    assert p_home == pytest.approx(0.5)
    assert p_away == pytest.approx(0.5)


def test_matches_by_team_keys_both_sides_with_own_prob():
    by_team = tp.matches_by_team(tp.parse_thunderpick_matches(FIXTURE))
    assert set(by_team) == {"lua gaming", "ub alma mater"}
    home = by_team["lua gaming"]
    away = by_team["ub alma mater"]
    assert home["series_p"] == pytest.approx(0.81566, abs=1e-4)
    assert away["series_p"] == pytest.approx(0.18434, abs=1e-4)
    # Each side carries its OWN prob, its opponent, best_of, and match id.
    assert home["opponent"] == "UB Alma Mater"
    assert away["opponent"] == "LUA Gaming"
    assert home["best_of"] == 3 and away["best_of"] == 3
    assert home["match_id"] == 2367007
    assert home["series_p"] + away["series_p"] == pytest.approx(1.0)


def test_normalize_team_lowercases_strips_and_applies_alias(monkeypatch):
    assert tp._normalize_team("  Team Alpha  ") == "team alpha"
    # Alias is applied AFTER lowercasing+stripping.
    monkeypatch.setitem(tp.TEAM_ALIASES, "tp display name", "canonical name")
    assert tp._normalize_team("  TP Display Name ") == "canonical name"


def test_matches_by_team_uses_alias(monkeypatch):
    monkeypatch.setitem(tp.TEAM_ALIASES, "lua gaming", "lua")
    by_team = tp.matches_by_team(tp.parse_thunderpick_matches(FIXTURE))
    assert "lua" in by_team and "lua gaming" not in by_team
    assert by_team["lua"]["series_p"] == pytest.approx(0.81566, abs=1e-4)


def test_fetch_function_exists_but_is_not_called():
    # LOCAL-ONLY Camoufox fetch: import-smoke only, never invoked in CI.
    assert callable(tp.fetch_thunderpick_lol)
    assert tp.LOL_GAME_ID == 3


# ---- real live payload: end-to-end parse + normalization + devig ------------


def test_parse_real_live_payload_survivors_and_normalization():
    """The full captured slate (7 rows) parses to exactly 4 real LoL matches:
    the gameId:32 row is filtered (non-LoL), the market:null placeholder is
    skipped, and the 1.0/1.0 suspended-odds "LUA Gaming vs UB Alma Mater" is
    skipped (Fix 3). Double-space and trailing-space team names normalize to
    their single-space / stripped join keys (Fix 2), and the FearX (away)
    devigged series price is the ~0.57 favorite from the 2.16/1.63 Bo1."""
    payload = json.loads(LIVE_FIXTURE_PATH.read_text(encoding="utf-8"))
    rows = tp.parse_thunderpick_matches(payload)

    # 4 survivors: 6 LoL rows minus the market:null placeholder and the 1.0/1.0
    # suspended match; the gameId:32 (Valorant) row is filtered out.
    assert len(rows) == 4
    match_ids = {r["match_id"] for r in rows}
    assert match_ids == {2349543, 2375795, 2359250, 2366966}
    assert 2367007 not in match_ids   # 1.0/1.0 suspended odds skipped
    assert 9999999 not in match_ids   # gameId 32 (non-LoL) filtered

    by_team = tp.matches_by_team(rows)
    # Double-space "Weibo  Gaming" collapses to the single-space join key.
    assert "weibo gaming" in by_team
    # Trailing-space "Team Solid " strips to "team solid".
    assert "team solid" in by_team

    # FearX is the AWAY side of both the Bo3 (2.4/1.5) and the Bo1 (2.16/1.63);
    # matches_by_team keeps the last-seen (the Bo1), whose away devig is ~0.57.
    fearx = by_team["fearx"]
    assert fearx["series_p"] == pytest.approx(0.5699, abs=1e-3)
    assert fearx["best_of"] == 1
    assert fearx["series_p"] > 0.5   # the favorite


def test_parse_real_live_payload_skips_suspended_1_0_odds():
    """Fix 3 in isolation: a 1.0/1.0 market is dropped (no fake 0.5/0.5), so
    neither of its teams appears in the by-team index."""
    payload = json.loads(LIVE_FIXTURE_PATH.read_text(encoding="utf-8"))
    by_team = tp.matches_by_team(tp.parse_thunderpick_matches(payload))
    assert "lua gaming" not in by_team
    assert "ub alma mater" not in by_team
