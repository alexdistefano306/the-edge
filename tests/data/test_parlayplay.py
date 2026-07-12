"""ParlayPlay adapter: parses the staged crossgame/offering capture into the
canonical DFS-prop shape. Numbers asserted against tests/fixtures/recon/
parlayplay_rows.json (the same live capture, normalized to book-row form)."""
import json
from pathlib import Path

from edge.data.parlayplay import parse_offering, _decimal_to_american

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "parlayplay_sample.json").read_text(encoding="utf-8"))


def test_decimal_to_american_matches_captured_conversions():
    assert _decimal_to_american(2.44) == 144      # >= 2.0 -> (d-1)*100
    assert _decimal_to_american(1.34) == -294     # < 2.0  -> -100/(d-1)
    assert _decimal_to_american(1.6) == -167
    assert _decimal_to_american(0.0) is None       # 0.0 == side not offered
    assert _decimal_to_american(None) is None


def test_parses_mlb_main_lines_with_two_sided_and_one_sided():
    props = parse_offering(_sample(), "mlb", mlb_team_names=True)
    by = {(p["player"], p["prop_type"]): p for p in props}
    assert all(p["platform"] == "parlayplay" for p in props)

    hits = by[("Gunnar Henderson", "Hits")]           # main line 1.5, both sides
    assert hits["line"] == 1.5
    assert hits["odds"]["over"]["american"] == 144
    assert hits["odds"]["under"]["american"] == -294
    assert hits["team"] == "Baltimore Orioles"         # full_name (mlb_team_names=True)

    # challengeName "Hits + Runs + RBIs" is canonicalized by canonical_stat to the
    # engine's cross-book key "Hits+Runs+RBIs" (see edge/sources.STAT_ALIASES); the
    # canonical form is what the adapter emits and what joins PP/UD.
    hrr = by[("Gunnar Henderson", "Hits+Runs+RBIs")]  # main line one-sided
    assert hrr["odds"]["over"]["american"] == -167
    assert hrr["odds"]["under"]["american"] is None

    singles = by[("Gunnar Henderson", "Singles")]
    assert (singles["odds"]["over"]["american"], singles["odds"]["under"]["american"]) == (-156, -106)


def test_parses_wnba_and_keeps_raw_abbr_when_not_mlb():
    props = parse_offering(_sample(), "wnba", mlb_team_names=False)
    stew = {p["prop_type"]: p for p in props if p["player"] == "Breanna Stewart"}
    assert stew["Points"]["odds"]["over"]["american"] == -115
    assert stew["Points"]["odds"]["under"]["american"] == -132
    assert stew["Rebounds"]["odds"]["under"]["american"] is None   # main line one-sided
    assert stew["Assists"]["odds"]["under"]["american"] == 113
    assert stew["Points"]["team"] == "NYL"             # raw abbr, NOT full_name


def test_wrong_league_key_yields_nothing():
    assert parse_offering(_sample(), "nhl") == []      # PP short not carried here
    assert parse_offering(_sample(), "unknown-key") == []
