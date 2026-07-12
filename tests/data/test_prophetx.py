"""ProphetX exchange adapter: parses the staged events/{id}/markets capture. The
player name is the market 'name' minus its stat-label suffix; prop_type is
categoryName; each marketLine is one fixed line, top-of-book best price per side.
Numbers asserted against tests/fixtures/recon/prophetx_rows.json."""
import json
from pathlib import Path

from edge.data.prophetx import parse_markets, _player_from

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "prophetx_sample.json").read_text(encoding="utf-8"))


def test_player_from_strips_stat_label_suffix():
    assert _player_from("Robert Gasser Total Pitching Strikeouts", "Strikeouts") == "Robert Gasser"
    assert _player_from("Breanna Stewart Total Rebounds", "Rebounds") == "Breanna Stewart"
    assert _player_from("Paul Skenes Runs Allowed", "Runs Allowed") == "Paul Skenes"


def test_parses_mlb_two_sided_and_one_sided_lines():
    props = parse_markets(_sample()["mlb_event_markets"], league_key="mlb")
    assert all(p["platform"] == "prophetx" for p in props)
    by = {(p["player"], p["line"]): p for p in props if p["prop_type"] == "Strikeouts"}

    gasser = by[("Robert Gasser", 4.5)]                # two-sided
    assert gasser["odds"]["over"]["american"] == -172
    assert gasser["odds"]["under"]["american"] == 136

    mis = by[("Jacob Misiorowski", 8.5)]               # under-only (over levels empty)
    assert mis["odds"]["over"]["american"] is None
    assert mis["odds"]["under"]["american"] == 111


def test_parses_wnba_market():
    props = parse_markets(_sample()["wnba_event_markets"], league_key="wnba")
    stew = next(p for p in props if p["player"] == "Breanna Stewart" and p["prop_type"] == "Rebounds")
    assert stew["line"] == 7.5
    assert stew["odds"]["over"]["american"] == -178
    assert stew["odds"]["under"]["american"] == -355


def test_market_with_no_priced_level_is_dropped():
    empty = [{"name": "Nobody Total Hits", "categoryName": "Hits",
              "subType": "player_total_hits",
              "marketLines": [{"selections": [[], []]}]}]
    assert parse_markets(empty) == []
