"""Rebet CDN adapter: parses the staged live capture (2026-07-12 WNBA slate) at
tests/fixtures/recon/rebet_wnba_props.json. Player names ship 'Last, First' and
are normalized to 'First Last'; the line lives in a pipe-delimited `specifiers`
string, not its own field; the stat is embedded in a noisy market `name`."""
import json
from pathlib import Path

from edge.data.rebet import parse_events, _normalize_player, _parse_american, _line_from_specifiers

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "rebet_wnba_props.json").read_text(encoding="utf-8"))


def test_normalizes_last_comma_first_player_names():
    assert _normalize_player("Atkins, Ariel") == "Ariel Atkins"
    assert _normalize_player("Canada, Jordin") == "Jordin Canada"
    assert _normalize_player("Ogwumike, Nneka") == "Nneka Ogwumike"
    assert _normalize_player("NoComma") == "NoComma"       # defensive passthrough
    assert _normalize_player(None) is None


def test_parses_american_odds_strings_incl_plus_sign():
    assert _parse_american("-108") == -108
    assert _parse_american("+121") == 121
    assert _parse_american("-162") == -162
    assert _parse_american(None) is None
    assert _parse_american("") is None


def test_line_from_specifiers():
    assert _line_from_specifiers("player=sr:player:1151490|total=10.5") == 10.5
    assert _line_from_specifiers("player=sr:player:1152198|total=4.5") == 4.5
    assert _line_from_specifiers("") is None                # Game Lines market
    assert _line_from_specifiers(None) is None


def test_parses_two_sided_player_props_with_normalized_name_and_line():
    props = parse_events(_sample())
    assert all(p["platform"] == "rebet" for p in props)
    by = {(p["player"], p["prop_type"]): p for p in props}

    atkins = by[("Ariel Atkins", "Points")]
    assert atkins["line"] == 10.5
    assert atkins["odds"]["over"]["american"] == -108
    assert atkins["odds"]["under"]["american"] == -123
    assert atkins["team"] == "Los Angeles Sparks"


def test_positive_american_odds_string_parsed_in_context():
    props = parse_events(_sample())
    canada = next(p for p in props if p["player"] == "Jordin Canada")
    assert canada["prop_type"] == "Rebounds"
    assert canada["line"] == 4.5
    assert canada["odds"]["over"]["american"] == 121     # "+121" -> 121
    assert canada["odds"]["under"]["american"] == -162


def test_canonical_prop_types_points_and_rebounds():
    props = parse_events(_sample())
    types = {p["player"]: p["prop_type"] for p in props}
    assert types["Ariel Atkins"] == "Points"
    assert types["Jordin Canada"] == "Rebounds"
    assert types["Nneka Ogwumike"] == "Rebounds"


def test_game_lines_market_is_skipped():
    props = parse_events(_sample())
    # The fixture's "Which team wins?" Game Lines market must never surface as a
    # prop -- no team-name-only entries, and the prop count matches exactly the
    # 3 Player Props markets in the fixture (Atkins/Canada/Ogwumike).
    assert len(props) == 3
    assert not any(p["player"] in ("Atlanta Dream", "Los Angeles Sparks") for p in props)


def test_empty_and_malformed_payloads_yield_no_props():
    assert parse_events({}) == []
    assert parse_events(None) == []
    assert parse_events({"data": {"events": []}}) == []
