"""Parser tests for the DK browser fetcher. NO browser is launched here — only
the PURE `parse_dk_sportscontent` is exercised, against the real live 15221
(Strikeouts Thrown O/U) payload captured from DK in-browser on 2026-07-10."""
import json
from pathlib import Path

from edge.data.dk_browser import parse_dk_sportscontent
from edge.sources import canonical_stat

FIXTURE = Path(__file__).parent / "fixtures" / "dk_props.json"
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
