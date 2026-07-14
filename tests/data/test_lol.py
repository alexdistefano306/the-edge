"""LoL data adapter tests. Cargo + OE parsers are PURE and exercised against
hand-built fixtures matching the confirmed schemas (see edge/data/lol.py's
module docstring); no live network is used anywhere in this file. The
`fetch_*` live functions are LOCAL-ONLY and are never exercised here (mirrors
tests/data/test_dk_browser.py's posture)."""
import json
from pathlib import Path

from edge.calib import REALIZED
from edge.data.lol import (
    ROW_KEYS,
    build_team_league_map,
    infer_league,
    join_player_games,
    parse_cargo_games,
    parse_cargo_players,
    parse_oe_csv,
    parse_schedule,
    realized_for_date,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "lol"
CARGO_PLAYERS = FIXTURES / "cargo_players.json"
CARGO_GAMES = FIXTURES / "cargo_games.json"
OE_SAMPLE = FIXTURES / "oe_sample.csv"
SCHEDULE = FIXTURES / "schedule.json"


def _load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _joined_fixture_rows():
    players = parse_cargo_players(_load_json(CARGO_PLAYERS))
    games = parse_cargo_games(_load_json(CARGO_GAMES))
    return join_player_games(players, games)


# ---- Cargo parse + join -----------------------------------------------------


def test_parse_cargo_players_yields_raw_rows_with_coerced_numerics():
    players = parse_cargo_players(_load_json(CARGO_PLAYERS))
    assert len(players) == 8   # 4 players x 2 maps
    faker_g1 = next(p for p in players if p["Name"] == "Faker2" and p["GameId"] == "G1")
    assert faker_g1["Kills"] == 5
    assert isinstance(faker_g1["Kills"], int)
    assert faker_g1["Role"] == "Mid"


def test_parse_cargo_games_keyed_by_game_id():
    games = parse_cargo_games(_load_json(CARGO_GAMES))
    assert set(games) == {"G1", "G2"}
    assert games["G1"]["Team1Kills"] == 14
    assert games["G1"]["Team2Kills"] == 9
    assert games["G1"]["Winner"] == "Team Alpha"
    assert games["G1"]["MatchId"] == "M1"


def test_join_player_games_yields_normalized_row_shape():
    rows = _joined_fixture_rows()
    assert len(rows) == 8
    for row in rows:
        assert set(row) == ROW_KEYS


def test_join_player_games_derives_game_number_by_datetime_order():
    rows = _joined_fixture_rows()
    faker_rows = {r["game_number"]: r for r in rows if r["player"] == "Faker2"}
    assert set(faker_rows) == {1, 2}
    assert faker_rows[1]["game_id"] == "G1"
    assert faker_rows[1]["kills"] == 5
    assert faker_rows[2]["game_id"] == "G2"
    assert faker_rows[2]["kills"] == 7


def test_join_player_games_et_date_not_naive_utc_slice():
    # DateTime_UTC "2026-07-11 00:30:00" is 2026-07-10 20:30 EDT (UTC-4 in
    # July) -- a naive slice of the UTC string would wrongly land on 07-11.
    rows = _joined_fixture_rows()
    assert all(r["date"] == "2026-07-10" for r in rows)


def test_join_player_games_carries_team_and_opponent_and_win_loss_context():
    rows = _joined_fixture_rows()
    ruler_g1 = next(r for r in rows if r["player"] == "Ruler2" and r["game_number"] == 1)
    assert ruler_g1["team"] == "Team Alpha"
    assert ruler_g1["opponent"] == "Team Beta"
    assert ruler_g1["winner"] == "Team Alpha"
    assert ruler_g1["team1_kills"] == 14
    assert ruler_g1["team2_kills"] == 9
    assert ruler_g1["match_id"] == "M1"
    assert ruler_g1["patch"] == "14.13"


# ---- Oracle's Elixir CSV (fallback) ----------------------------------------


def test_parse_oe_csv_yields_same_normalized_shape():
    rows = parse_oe_csv(OE_SAMPLE.read_text(encoding="utf-8"))
    assert rows
    for row in rows:
        assert set(row) == ROW_KEYS
        # OE's confirmed header has no Team1/Team2 split or result column.
        assert row["team1_kills"] is None
        assert row["team2_kills"] is None
        assert row["winner"] is None


def test_parse_oe_csv_row_count_and_values():
    rows = parse_oe_csv(OE_SAMPLE.read_text(encoding="utf-8"))
    names = [r["player"] for r in rows]
    # 8 real per-player rows (2 games x 4 players) + KeptPlayer (partial but
    # not LPL, so kept) = 9. The team-aggregate row and GhostPlayer's
    # partial+LPL row are both dropped.
    assert len(rows) == 9
    assert "GhostPlayer" not in names
    assert "Team Alpha" not in names   # the position=="team" aggregate row
    assert "KeptPlayer" in names
    faker_g1 = next(r for r in rows if r["player"] == "Faker2" and r["game_number"] == 1)
    assert faker_g1["kills"] == 5
    assert faker_g1["assists"] == 6
    assert faker_g1["team_kills"] == 14
    assert faker_g1["opponent"] == "Team Beta"


def test_parse_oe_csv_skips_partial_lpl_but_keeps_other_partial():
    rows = parse_oe_csv(OE_SAMPLE.read_text(encoding="utf-8"))
    kept = next(r for r in rows if r["player"] == "KeptPlayer")
    assert kept["tournament"] == "LEC"


def test_parse_oe_csv_empty_on_unrecognized_header():
    assert parse_oe_csv("a,b,c\n1,2,3\n") == []


# ---- Format gate (lolesports schedule) -------------------------------------


def test_parse_schedule_bestof_is_flagged():
    sched = parse_schedule(_load_json(SCHEDULE))
    assert sched["100001"] == {"best_of": 3, "is_bestof": True}


def test_parse_schedule_playall_is_not_bestof():
    # playAll count=2 (both maps always played -- a minor-league format) must
    # NOT be treated as a Bo-anything, even though count alone looks Bo3-like.
    sched = parse_schedule(_load_json(SCHEDULE))
    assert sched["100002"]["is_bestof"] is False
    assert sched["100002"]["best_of"] is None


# ---- Grading resolution: realized_for_date ---------------------------------


def test_realized_for_date_sums_maps_1_2():
    rows = _joined_fixture_rows()
    out = realized_for_date("2026-07-10", rows)
    assert out["ruler2"]["kills_map_1"] == 6.0
    assert out["ruler2"]["kills_maps_1_2"] == 6.0 + 8.0
    assert out["ruler2"]["assists_maps_1_2"] == 4.0 + 5.0
    assert out["faker2"]["kills_maps_1_2"] == 5.0 + 7.0
    assert out["faker2"]["assists_maps_1_2"] == 6.0 + 8.0
    assert out["showmaker2"]["kills_maps_1_2"] == 2.0 + 3.0


def test_realized_for_date_wrong_date_yields_no_rows():
    rows = _joined_fixture_rows()
    out = realized_for_date("2099-01-01", rows)
    assert out == {}


def test_realized_for_date_drops_double_series_same_day_player():
    rows = [
        {"player": "Solo Guy", "team": "Team X", "opponent": "Team Y", "role": "Mid",
         "side": "Blue", "kills": 5, "deaths": 1, "assists": 4, "cs": 300,
         "team_kills": 12, "game_id": "X1G1", "match_id": "X1", "date": "2026-07-12",
         "tournament": "LCK", "gamelength_min": 30.0, "team1_kills": 12,
         "team2_kills": 8, "winner": "Team X", "patch": "14.13", "game_number": 1},
        {"player": "Dup Player", "team": "Team X", "opponent": "Team Y", "role": "Bot",
         "side": "Blue", "kills": 6, "deaths": 2, "assists": 3, "cs": 280,
         "team_kills": 12, "game_id": "X1G1", "match_id": "X1", "date": "2026-07-12",
         "tournament": "LCK", "gamelength_min": 30.0, "team1_kills": 12,
         "team2_kills": 8, "winner": "Team X", "patch": "14.13", "game_number": 1},
        {"player": "Dup Player", "team": "Team Z", "opponent": "Team W", "role": "Bot",
         "side": "Red", "kills": 9, "deaths": 0, "assists": 1, "cs": 310,
         "team_kills": 20, "game_id": "X2G1", "match_id": "X2", "date": "2026-07-12",
         "tournament": "LPL", "gamelength_min": 28.0, "team1_kills": 20,
         "team2_kills": 5, "winner": "Team Z", "patch": "14.13", "game_number": 1},
    ]
    out = realized_for_date("2026-07-12", rows)
    assert "solo guy" in out
    assert out["solo guy"]["kills_map_1"] == 5.0
    assert "dup player" not in out   # ambiguous -- dropped, never guessed


def test_realized_for_date_hint_disambiguates_double_series():
    rows = [
        {"player": "Dup Player", "team": "Team X", "opponent": "Team Y", "role": "Bot",
         "side": "Blue", "kills": 6, "deaths": 2, "assists": 3, "cs": 280,
         "team_kills": 12, "game_id": "X1G1", "match_id": "X1", "date": "2026-07-12",
         "tournament": "LCK", "gamelength_min": 30.0, "team1_kills": 12,
         "team2_kills": 8, "winner": "Team X", "patch": "14.13", "game_number": 1},
        {"player": "Dup Player", "team": "Team Z", "opponent": "Team W", "role": "Bot",
         "side": "Red", "kills": 9, "deaths": 0, "assists": 1, "cs": 310,
         "team_kills": 20, "game_id": "X2G1", "match_id": "X2", "date": "2026-07-12",
         "tournament": "LPL", "gamelength_min": 28.0, "team1_kills": 20,
         "team2_kills": 5, "winner": "Team Z", "patch": "14.13", "game_number": 1},
    ]
    out = realized_for_date("2026-07-12", rows,
                            hints={"dup player": {"opponent": "Team W"}})
    assert out["dup player"]["kills_map_1"] == 9.0


# ---- REALIZED['lol'] extractors --------------------------------------------


def test_realized_lol_extractors_read_pre_aggregated_keys():
    stats = {"kills": 12.0, "assists": 14.0, "kills_map_1": 5.0,
             "assists_map_1": 6.0, "kills_maps_1_2": 12.0, "assists_maps_1_2": 14.0}
    assert REALIZED["lol"]["Kills (Map 1)"](stats) == 5.0
    assert REALIZED["lol"]["Kills (Maps 1-2)"](stats) == 12.0
    assert REALIZED["lol"]["Assists (Maps 1-2)"](stats) == 14.0


def test_realized_lol_extractors_none_on_missing_key_never_zero_fill():
    assert REALIZED["lol"]["Kills (Maps 1-2)"]({}) is None
    assert REALIZED["lol"]["Kills (Map 1)"]({"assists_maps_1_2": 3.0}) is None


def test_realized_for_date_output_feeds_realized_lol_extractor_end_to_end():
    rows = _joined_fixture_rows()
    stats = realized_for_date("2026-07-10", rows)
    assert REALIZED["lol"]["Kills (Maps 1-2)"](stats["ruler2"]) == 14.0
    assert REALIZED["lol"]["Kills (Map 1)"](stats["ruler2"]) == 6.0


# ---- League inference -------------------------------------------------------


def test_infer_league_maps_known_team_from_historical_rows():
    rows = _joined_fixture_rows()
    team_map = build_team_league_map(rows)
    assert infer_league("Team Alpha", team_map) == "LCK"
    assert infer_league("team alpha", team_map) == "LCK"   # case-insensitive


def test_infer_league_unknown_team_returns_none():
    rows = _joined_fixture_rows()
    team_map = build_team_league_map(rows)
    assert infer_league("Some Random Team", team_map) is None
    assert infer_league("Team Alpha") is None   # no map passed -> fail soft None
