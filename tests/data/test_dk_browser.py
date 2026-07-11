"""Parser tests for the DK browser fetcher. NO browser is launched here — only
the PURE `parse_dk_sportscontent` is exercised, against the real live 15221
(Strikeouts Thrown O/U) payload captured from DK in-browser on 2026-07-10."""
import json
from pathlib import Path

from edge.data.dk_browser import (
    parse_dk_sportscontent, _select_subcategory_ids, _league_ids_from_request_urls,
    NAV_URL, MARKETS_URL,
)
from edge.sources import canonical_stat

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = FIXTURES / "dk_props.json"


def _fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))
# Expected prop_type is whatever canonical_stat maps the DK marketType name to.
# This stays correct whether or not Task 2 has added the "strikeouts thrown o/u"
# alias (pass-through today, "Strikeouts" once aliased).
K_PROP = canonical_stat("Strikeouts Thrown O/U")


def _load():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_parses_two_sided_pitcher_k_rows():
    rows = parse_dk_sportscontent(_load())
    assert rows, "expected pitcher-K rows from the live fixture"
    # Every row is a normalized DK book row with the pitcher-K prop type.
    for r in rows:
        assert r["book"] == "dk"
        assert r["prop_type"] == K_PROP
        assert isinstance(r["line"], float)
        assert r["player"]
    # The verified McLean sample: Over 6.5 -123 / Under 6.5 -104.
    mclean = next(r for r in rows if r["player"] == "Nolan McLean")
    assert mclean["line"] == 6.5
    assert mclean["over_american"] == -123
    assert mclean["under_american"] == -104


def test_unicode_minus_normalized_to_real_negative_int():
    rows = parse_dk_sportscontent(_load())
    # Jack Flaherty ships Over "−136" (unicode minus) / Under "+107".
    flaherty = next(r for r in rows if r["player"] == "Jack Flaherty")
    assert flaherty["over_american"] == -136
    assert isinstance(flaherty["over_american"], int)
    assert flaherty["over_american"] < 0
    assert flaherty["under_american"] == 107
    # No american value retains the raw unicode-minus string.
    for r in rows:
        for k in ("over_american", "under_american"):
            assert r[k] is None or isinstance(r[k], int)


def test_accepts_raw_json_string():
    rows = parse_dk_sportscontent(FIXTURE.read_text(encoding="utf-8"))
    assert any(r["player"] == "Nolan McLean" for r in rows)


def test_drops_team_only_market_without_player_participant():
    payload = {
        "markets": [
            {"id": "M_TEAM", "name": "Mets Team Total Bases O/U",
             "marketType": {"name": "Total Bases O/U"}},
            {"id": "M_PLAYER", "name": "Some Pitcher Strikeouts Thrown O/U",
             "marketType": {"name": "Strikeouts Thrown O/U"}},
        ],
        "selections": [
            # Team market: participant type is Team -> must be dropped.
            {"marketId": "M_TEAM", "label": "Over", "points": 7.5,
             "displayOdds": {"american": "-110"},
             "participants": [{"name": "New York Mets", "type": "Team"}]},
            {"marketId": "M_TEAM", "label": "Under", "points": 7.5,
             "displayOdds": {"american": "-110"},
             "participants": [{"name": "New York Mets", "type": "Team"}]},
            # Player market: kept.
            {"marketId": "M_PLAYER", "label": "Over", "points": 5.5,
             "displayOdds": {"american": "−115"},
             "participants": [{"name": "Some Pitcher", "type": "Player"}]},
            {"marketId": "M_PLAYER", "label": "Under", "points": 5.5,
             "displayOdds": {"american": "-105"},
             "participants": [{"name": "Some Pitcher", "type": "Player"}]},
        ],
    }
    rows = parse_dk_sportscontent(payload)
    assert rows == [{
        "book": "dk", "player": "Some Pitcher", "prop_type": K_PROP,
        "line": 5.5, "over_american": -115, "under_american": -105,
    }]


def test_one_sided_market_yields_none_for_missing_side():
    payload = {
        "markets": [{"id": "M1", "marketType": {"name": "Strikeouts Thrown O/U"}}],
        "selections": [
            {"marketId": "M1", "label": "Over", "points": 6.5,
             "displayOdds": {"american": "-120"},
             "participants": [{"name": "Solo Guy", "type": "Player"}]},
        ],
    }
    rows = parse_dk_sportscontent(payload)
    assert rows == [{
        "book": "dk", "player": "Solo Guy", "prop_type": K_PROP,
        "line": 6.5, "over_american": -120, "under_american": None,
    }]


def test_empty_payload_returns_empty_list():
    assert parse_dk_sportscontent({}) == []
    assert parse_dk_sportscontent({"markets": [], "selections": []}) == []


# --------------------------------------------------------------------------- #
# WNBA: participant type == 'Player' -> individual=False path (real fixture)     #
# --------------------------------------------------------------------------- #

def test_wnba_points_parses_with_individual_false():
    rows = parse_dk_sportscontent(_fixture("dk_wnba_markets.json"))
    assert rows, "expected WNBA Points O/U rows"
    pts = canonical_stat("Points O/U")
    for r in rows:
        assert r["book"] == "dk"
        assert r["prop_type"] == pts
        assert isinstance(r["line"], float) and r["player"]
    wilson = next(r for r in rows if r["player"] == "A'ja Wilson")
    assert isinstance(wilson["over_american"], int)
    # Default flag reaches the Player-typed athletes; individual=True is a superset.
    assert parse_dk_sportscontent(_fixture("dk_wnba_markets.json"), individual=True)


# --------------------------------------------------------------------------- #
# Tennis: DK types the athlete as 'Team' -> only individual=True yields rows     #
# --------------------------------------------------------------------------- #

def test_tennis_needs_individual_flag_asymmetry():
    payload = _fixture("dk_tennis_markets.json")
    # The athlete is typed 'Team', so the default Player filter drops everything.
    assert parse_dk_sportscontent(payload, individual=False) == []
    # individual=True keeps the single-player O/U markets by shape.
    rows = parse_dk_sportscontent(payload, individual=True)
    aces = canonical_stat("Player Aces O/U")
    by = {r["player"]: r for r in rows}
    assert by["Linda Noskova"]["line"] == 4.5
    assert by["Linda Noskova"]["over_american"] == 105
    assert by["Linda Noskova"]["under_american"] == -150
    assert by["Karolina Muchova"]["line"] == 5.5
    assert all(r["prop_type"] == aces and r["book"] == "dk" for r in rows)


def test_individual_flag_drops_two_participant_match_totals():
    # A market whose O/U pair references TWO distinct athletes is a match total,
    # not a single-player prop, so individual=True must drop it.
    payload = {
        "markets": [
            {"id": "SOLO", "marketType": {"name": "Player Aces O/U"}},
            {"id": "MATCH", "marketType": {"name": "Total Aces O/U"}},
        ],
        "selections": [
            {"marketId": "SOLO", "label": "Over", "points": 4.5,
             "displayOdds": {"american": "+100"},
             "participants": [{"name": "Solo Player", "type": "Team"}]},
            {"marketId": "SOLO", "label": "Under", "points": 4.5,
             "displayOdds": {"american": "-120"},
             "participants": [{"name": "Solo Player", "type": "Team"}]},
            {"marketId": "MATCH", "label": "Over", "points": 20.5,
             "displayOdds": {"american": "-110"},
             "participants": [{"name": "Player A", "type": "Team"}]},
            {"marketId": "MATCH", "label": "Under", "points": 20.5,
             "displayOdds": {"american": "-110"},
             "participants": [{"name": "Player B", "type": "Team"}]},
        ],
    }
    rows = parse_dk_sportscontent(payload, individual=True)
    assert [r["player"] for r in rows] == ["Solo Player"]


# --------------------------------------------------------------------------- #
# Subcategory selection: WNBA hints pick O/U subcats, skip milestone subcats     #
# --------------------------------------------------------------------------- #

WNBA_HINTS = ("points o/u", "rebounds o/u", "assists o/u", "threes o/u",
              "pts + reb + ast o/u", "pts + ast o/u", "ast + reb o/u", "pts + reb o/u")


def test_wnba_hints_select_ou_subcats_only():
    nav = _fixture("dk_wnba_nav.json")
    ids = _select_subcategory_ids(nav, WNBA_HINTS)
    by_id = {s["id"]: s["name"] for s in nav["subcategories"]}
    picked = {by_id[i] for i in ids}
    # The eight two-sided O/U subcats are selected.
    assert picked == {
        "Points O/U", "Rebounds O/U", "Assists O/U", "Threes O/U",
        "Pts + Reb + Ast O/U", "Pts + Ast O/U", "Ast + Reb O/U", "Pts + Reb O/U",
    }
    # Milestone 'Points' / 'Double-Double' / 'Triple-Double' / 'Game' are skipped
    # even though they share words with the hints.
    assert 16312 not in ids and 16477 not in ids  # 'Points' (milestone)
    assert 13762 not in ids and 13759 not in ids   # Double/Triple-Double


# --------------------------------------------------------------------------- #
# League-id discovery helper (pure): parse captured sportscontent request URLs   #
# --------------------------------------------------------------------------- #

def test_league_ids_extracted_from_captured_urls():
    urls = [
        "https://sportsbook.draftkings.com/static/app.js",          # ignored (not sportscontent)
        NAV_URL.format(league="44300"),                             # /v1/leagues/<id>
        MARKETS_URL.format(league="44337", SC="19491"),             # templateVars + OData leagueId
        NAV_URL.format(league="44300"),                             # dup -> collapsed
        "https://analytics.example.com/collect?templateVars=999",   # ignored (not sportscontent)
    ]
    assert _league_ids_from_request_urls(urls) == ["44300", "44337"]


def test_league_ids_empty_when_nothing_captured():
    assert _league_ids_from_request_urls([]) == []
    assert _league_ids_from_request_urls(["https://x.com/nothing"]) == []
