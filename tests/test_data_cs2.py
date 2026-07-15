"""CS2 (bo3.gg) data adapter tests. The parsers are PURE and exercised against
hand-built fixtures matching the schema CONFIRMED live from bo3.gg during recon
(see edge/data/cs2.py's module docstring for the confirmed-vs-provisional list);
no live network is used anywhere in this file. The `fetch_*` live functions are
LOCAL-ONLY (residential-IP posture, mirrors tests/data/test_dk_browser.py and
tests/data/test_lol.py) and are NEVER exercised here.

Fixtures are built INLINE (Python dicts mirroring the bo3.gg JSON shapes) rather
than as separate files, to keep the change surface to exactly the three files the
task allows to touch."""
import pytest

from edge.calib import REALIZED
from edge.data import cs2
from edge.data.cs2 import (
    ROW_KEYS,
    join_match_players,
    parse_match_detail,
    parse_match_list,
    parse_players_stats,
    realized_for_date,
)


# ---------------------------------------------------------------------------
# Inline fixtures -- shaped to the CONFIRMED bo3.gg schema
# ---------------------------------------------------------------------------


def _player_row(nickname, kills, deaths, assists, headshots, game_id,
                clan="MOUZ", enemy="Vitality", win=1, spid=1):
    """One /games/{id}/players_stats row, confirmed shape: kills/assists/
    headshots ints, deaths under the SINGULAR key `death`, player name under
    steam_profile.nickname, team under clan_name / enemy_clan_name."""
    return {
        "id": 397000 + spid + game_id,
        "game_id": game_id,
        "steam_profile_id": spid,
        "clan_name": clan,
        "enemy_clan_name": enemy,
        "win": win,
        "kills": kills,
        "death": deaths,          # SINGULAR -- confirmed bo3.gg field name
        "assists": assists,
        "headshots": headshots,   # confirmed: an integer HS-kill count, not a %
        "adr": 75.0,
        "steam_profile": {
            "id": spid, "nickname": nickname,
            "player": {"id": spid, "nickname": nickname, "slug": nickname.lower()},
        },
        "team_clan": {"clan_name": clan,
                      "team": {"id": 765, "name": clan, "slug": clan.lower()}},
    }


def _match_detail(game_version=2, start="2026-07-11T00:30:00.000+00:00",
                  games=None, bo_type=3, status="finished", match_id=1,
                  slug="mouz-vs-vitality-11-07-2026", t1=2, t2=0):
    return {
        "id": match_id, "slug": slug, "status": status, "parsed_status": "done",
        "bo_type": bo_type, "game_version": game_version,
        "start_date": start, "end_date": "2026-07-11T02:00:00.000+00:00",
        "team1_score": t1, "team2_score": t2, "winner_team_id": 667,
        "maps_score": [True, True, False], "tournament_id": 100,
        "discipline_id": 1,
        "games": games if games is not None else [
            {"id": 5, "number": 1, "status": "finished",
             "map_name": "de_inferno", "rounds_count": 23},
            {"id": 6, "number": 2, "status": "finished",
             "map_name": "de_dust2", "rounds_count": 24},
        ],
    }


def _players_by_game():
    """frozen: (m1 k14/hs7) (m2 k20/hs11) -> maps1-2 k34/hs18, map1 k14/hs7.
    ropz:   (m1 k18/hs9) (m2 k22/hs13) -> maps1-2 k40/hs22."""
    return {
        5: parse_players_stats([
            _player_row("frozen", 14, 17, 5, 7, 5, spid=1),
            _player_row("ropz", 18, 10, 4, 9, 5, spid=2),
        ]),
        6: parse_players_stats([
            _player_row("frozen", 20, 15, 3, 11, 6, spid=1),
            _player_row("ropz", 22, 12, 6, 13, 6, spid=2),
        ]),
    }


def _joined_rows(match=None, players_by_game=None):
    match = _match_detail() if match is None else match
    pbg = _players_by_game() if players_by_game is None else players_by_game
    return join_match_players(parse_match_detail(match), pbg)


# ---------------------------------------------------------------------------
# parse_players_stats -- the confirmed per-map player row
# ---------------------------------------------------------------------------


def test_parse_players_stats_reads_death_singular_and_int_headshots():
    rows = parse_players_stats([_player_row("frozen", 14, 17, 5, 7, 5, spid=1)])
    assert len(rows) == 1
    r = rows[0]
    assert r["player"] == "frozen"
    assert r["kills"] == 14 and isinstance(r["kills"], int)
    assert r["deaths"] == 17            # read from the SINGULAR `death` field
    assert r["assists"] == 5
    assert r["headshots"] == 7 and isinstance(r["headshots"], int)
    assert r["team"] == "MOUZ"
    assert r["opponent"] == "Vitality"
    assert r["game_id"] == 5
    assert r["win"] == 1


def test_parse_players_stats_accepts_results_wrapper():
    # Defensive: the JSON:API family sometimes wraps rows as {"results": [...]}.
    bare = parse_players_stats([_player_row("frozen", 14, 17, 5, 7, 5)])
    wrapped = parse_players_stats({"results": [_player_row("frozen", 14, 17, 5, 7, 5)]})
    assert wrapped == bare


def test_parse_players_stats_drops_row_without_kills():
    bad = _player_row("ghost", 0, 0, 0, 0, 5)
    bad["kills"] = None
    assert parse_players_stats([bad]) == []


# ---------------------------------------------------------------------------
# _int -- float-shaped numeric coercion (pre-merge audit FIX A)
#
# int(str(v)) raises on a float-shaped value: int("14.0") is a ValueError (int()
# cannot parse a decimal point from a string), and so is str(14.0) -> "14.0" fed
# back through int(). The drop-gate in parse_players_stats tests `kills is None`
# BEFORE _int coerces it, so a present-but-float-shaped kills value (bo3.gg
# serializing an integer stat as 14.0, or a JSON round-trip through a cache file)
# passed the gate but then silently coerced to `default` (0) -- a real 14-kill
# map graded as 0 kills.
# ---------------------------------------------------------------------------


def test_int_coerces_float_shaped_values_to_the_real_int():
    assert cs2._int(14.0) == 14
    assert cs2._int("14.0") == 14
    assert cs2._int(14) == 14
    assert cs2._int("14") == 14


def test_int_default_for_genuinely_absent_or_unparseable_values():
    assert cs2._int(None) == 0
    assert cs2._int(None, default=-1) == -1
    assert cs2._int("") == 0
    assert cs2._int("x") == 0


def test_parse_players_stats_grades_float_shaped_kills_as_14_not_zero():
    # A NON-None float-shaped kills value must pass the drop-gate AND coerce to
    # its real integer value, never fall back to the 0 default -- that would
    # flip a real OVER into a mis-graded UNDER.
    row = _player_row("frozen", 14.0, 17, 5, 7, 5, spid=1)
    rows = parse_players_stats([row])
    assert len(rows) == 1
    assert rows[0]["kills"] == 14


def test_parse_players_stats_grades_string_float_shaped_kills_as_14_not_zero():
    row = _player_row("frozen", "14.0", 17, 5, 7, 5, spid=1)
    rows = parse_players_stats([row])
    assert len(rows) == 1
    assert rows[0]["kills"] == 14


# ---------------------------------------------------------------------------
# headshots gap vs. a genuine present zero (pre-merge audit FIX B)
#
# A GAP (field absent, or JSON-null) must parse to None so the strict maps-1-2
# sum DROPS it (same discipline kills already gets); a genuinely PRESENT zero
# (a player really recorded 0 headshots on a played map) must still sum as 0,
# never be conflated with the gap.
# ---------------------------------------------------------------------------


def test_parse_players_stats_headshots_absent_field_is_none_not_zero_fill():
    row = _player_row("frozen", 14, 17, 5, 0, 5, spid=1)
    del row["headshots"]   # genuinely absent field, not even a JSON null
    rows = parse_players_stats([row])
    assert rows[0]["headshots"] is None


def test_parse_players_stats_headshots_json_null_is_none_not_zero_fill():
    row = _player_row("frozen", 14, 17, 5, None, 5, spid=1)
    rows = parse_players_stats([row])
    assert rows[0]["headshots"] is None


def test_parse_players_stats_headshots_present_zero_stays_zero():
    row = _player_row("frozen", 14, 17, 5, 0, 5, spid=1)
    rows = parse_players_stats([row])
    assert rows[0]["headshots"] == 0


def test_realized_maps_1_2_headshots_drops_on_genuine_map_2_gap():
    # map 1 headshots=7 present; map 2 headshots ABSENT (a genuine gap) -- the
    # strict maps-1-2 sum must DROP (None), never silently read the gap as 0
    # and sum 7 + 0 = 7.
    match = _match_detail()
    game5_row = _player_row("frozen", 14, 17, 5, 7, 5, spid=1)
    game6_row = _player_row("frozen", 20, 15, 3, 0, 6, spid=1)
    del game6_row["headshots"]
    pbg = {5: parse_players_stats([game5_row]), 6: parse_players_stats([game6_row])}
    rows = join_match_players(parse_match_detail(match), pbg)
    out = realized_for_date("2026-07-10", rows)
    assert out["frozen"]["headshots_map_1"] == 7.0
    assert out["frozen"]["headshots_maps_1_2"] is None


def test_realized_maps_1_2_headshots_present_zero_sums_normally():
    # map 1 headshots=7, map 2 headshots=0 PRESENT (a legitimate real zero) --
    # 7 + 0 = 7 IS a valid sum here, unlike the gap case above.
    match = _match_detail()
    game5_row = _player_row("frozen", 14, 17, 5, 7, 5, spid=1)
    game6_row = _player_row("frozen", 20, 15, 3, 0, 6, spid=1)
    pbg = {5: parse_players_stats([game5_row]), 6: parse_players_stats([game6_row])}
    rows = join_match_players(parse_match_detail(match), pbg)
    out = realized_for_date("2026-07-10", rows)
    assert out["frozen"]["headshots_maps_1_2"] == 7.0


# ---------------------------------------------------------------------------
# parse_match_detail -- the CS2 (game_version==2) gate
# ---------------------------------------------------------------------------


def test_parse_match_detail_cs2_yields_games_with_map_numbers():
    m = parse_match_detail(_match_detail())
    assert m is not None
    assert m["game_version"] == 2
    assert m["bo_type"] == 3
    nums = {g["number"]: g for g in m["games"]}
    assert set(nums) == {1, 2}
    assert nums[1]["game_id"] == 5
    assert nums[1]["rounds_count"] == 23
    assert nums[2]["map_name"] == "de_dust2"


def test_parse_match_detail_rejects_csgo_game_version_1():
    # game_version 1 == CS:GO (the recon's sample match id=1 was CS:GO); it must
    # be excluded so legacy CS:GO maps never contaminate CS2 realized values.
    assert parse_match_detail(_match_detail(game_version=1)) is None


def test_parse_match_detail_accepts_match_wrapper():
    wrapped = parse_match_detail({"match": _match_detail()})
    assert wrapped is not None and wrapped["game_version"] == 2


# ---------------------------------------------------------------------------
# join_match_players -- normalized per-(player, map) rows
# ---------------------------------------------------------------------------


def test_join_match_players_yields_normalized_row_shape():
    rows = _joined_rows()
    assert len(rows) == 4          # 2 players x 2 maps
    for r in rows:
        assert set(r) == ROW_KEYS


def test_join_match_players_carries_map_number_and_stats():
    rows = _joined_rows()
    frozen = {r["game_number"]: r for r in rows if r["player"] == "frozen"}
    assert set(frozen) == {1, 2}
    assert frozen[1]["kills"] == 14 and frozen[1]["headshots"] == 7
    assert frozen[2]["kills"] == 20 and frozen[2]["headshots"] == 11
    assert frozen[1]["map_name"] == "de_inferno"
    assert frozen[1]["match_id"] == 1
    assert frozen[1]["game_version"] == 2


def test_join_match_players_et_date_not_naive_utc_slice():
    # start_date 2026-07-11T00:30:00 UTC is 2026-07-10 20:30 EDT (UTC-4 in
    # July) -- a naive slice of the UTC string would wrongly land on 07-11.
    rows = _joined_rows()
    assert rows and all(r["date"] == "2026-07-10" for r in rows)


def test_join_match_players_none_match_yields_no_rows():
    # A CS:GO match parses to None upstream; join must fail soft to [].
    assert join_match_players(None, _players_by_game()) == []


def test_join_csgo_match_end_to_end_yields_no_rows():
    rows = join_match_players(parse_match_detail(_match_detail(game_version=1)),
                              _players_by_game())
    assert rows == []


# ---------------------------------------------------------------------------
# realized_for_date -- grading resolution + maps-1-2 aggregation
# ---------------------------------------------------------------------------


def test_realized_for_date_sums_maps_1_2():
    out = realized_for_date("2026-07-10", _joined_rows())
    assert out["frozen"]["kills_map_1"] == 14.0
    assert out["frozen"]["kills_maps_1_2"] == 14.0 + 20.0
    assert out["frozen"]["headshots_maps_1_2"] == 7.0 + 11.0
    assert out["ropz"]["kills_maps_1_2"] == 18.0 + 22.0
    assert out["ropz"]["headshots_maps_1_2"] == 9.0 + 13.0


def test_realized_for_date_output_shape_keys():
    out = realized_for_date("2026-07-10", _joined_rows())
    assert set(out["frozen"]) == {
        "kills", "headshots", "kills_map_1", "headshots_map_1",
        "kills_maps_1_2", "headshots_maps_1_2",
    }


def test_realized_for_date_wrong_date_yields_no_rows():
    assert realized_for_date("2099-01-01", _joined_rows()) == {}


def test_realized_for_date_unplayed_map_2_not_graded_as_maps_1_2():
    # A match that never reached map 2 (only map 1 played -- a forfeit/retirement
    # after map 1, or a Bo1). Map 1 IS gradeable; maps-1-2 must DROP (None), never
    # be silently graded as "just map 1".
    one_map = _match_detail(games=[
        {"id": 5, "number": 1, "status": "finished",
         "map_name": "de_inferno", "rounds_count": 23},
        {"id": 6, "number": 2, "status": "not_started",
         "map_name": None, "rounds_count": None},
    ])
    pbg = {5: parse_players_stats([_player_row("frozen", 14, 17, 5, 7, 5, spid=1)])}
    out = realized_for_date("2026-07-10", join_match_players(parse_match_detail(one_map), pbg))
    assert out["frozen"]["kills_map_1"] == 14.0
    assert out["frozen"]["kills_maps_1_2"] is None
    assert out["frozen"]["headshots_maps_1_2"] is None


def test_realized_for_date_late_utc_lands_on_correct_et_date():
    late = _match_detail(start="2026-07-15T01:30:00.000+00:00",
                         slug="late-match", match_id=2)
    rows = join_match_players(parse_match_detail(late), _players_by_game())
    # 2026-07-15 01:30 UTC -> 2026-07-14 21:30 EDT
    assert realized_for_date("2026-07-14", rows)["frozen"]["kills_maps_1_2"] == 34.0
    assert realized_for_date("2026-07-15", rows) == {}


def test_realized_for_date_drops_double_series_same_day_player():
    # Same player in TWO distinct matches on one ET date -> ambiguous which
    # series a board (date, player) prop refers to -> DROP, never guess.
    def _row(player, kills, hs, match_id, game_number, opponent):
        return {
            "player": player, "team": "MOUZ", "opponent": opponent,
            "kills": kills, "deaths": 10, "assists": 4, "headshots": hs,
            "win": 1, "game_id": f"{match_id}g{game_number}", "match_id": match_id,
            "date": "2026-07-12", "game_number": game_number, "rounds_count": 24,
            "map_name": "de_mirage", "tournament": 100, "game_version": 2,
            "bo_type": 3,
        }
    rows = [
        _row("solo", 20, 10, "M1", 1, "Vitality"),
        _row("solo", 22, 12, "M1", 2, "Vitality"),
        _row("dup", 18, 9, "M1", 1, "Vitality"),
        _row("dup", 25, 14, "M2", 1, "NAVI"),   # a second, different series
    ]
    out = realized_for_date("2026-07-12", rows)
    assert "solo" in out
    assert out["solo"]["kills_maps_1_2"] == 42.0
    assert "dup" not in out                      # ambiguous -> dropped


def test_realized_for_date_hint_disambiguates_double_series():
    def _row(player, kills, hs, match_id, game_number, opponent):
        return {
            "player": player, "team": "MOUZ", "opponent": opponent,
            "kills": kills, "deaths": 10, "assists": 4, "headshots": hs,
            "win": 1, "game_id": f"{match_id}g{game_number}", "match_id": match_id,
            "date": "2026-07-12", "game_number": game_number, "rounds_count": 24,
            "map_name": "de_mirage", "tournament": 100, "game_version": 2,
            "bo_type": 3,
        }
    rows = [
        _row("dup", 18, 9, "M1", 1, "Vitality"),
        _row("dup", 25, 14, "M2", 1, "NAVI"),
    ]
    out = realized_for_date("2026-07-12", rows, hints={"dup": {"opponent": "NAVI"}})
    assert out["dup"]["kills_map_1"] == 25.0


# ---------------------------------------------------------------------------
# parse_match_list -- the paginated /matches list walk
# ---------------------------------------------------------------------------


def test_parse_match_list_unwraps_results_and_normalizes():
    payload = {
        "total": {"count": 2, "pages": 1, "offset": 0, "limit": 50},
        "results": [
            {"id": 124436, "slug": "a-vs-b", "status": "finished",
             "game_version": 2, "bo_type": 3,
             "start_date": "2026-07-11T00:30:00.000+00:00",
             "discipline_id": 1, "team1_score": 2, "team2_score": 1},
            {"id": None, "slug": None},   # junk row -> dropped
        ],
        "links": {"next": "/api/v1/matches?...offset=50..."},
    }
    rows = parse_match_list(payload)
    assert len(rows) == 1
    assert rows[0]["match_id"] == 124436
    assert rows[0]["slug"] == "a-vs-b"
    assert rows[0]["game_version"] == 2
    assert rows[0]["status"] == "finished"


def test_parse_match_list_accepts_bare_list():
    rows = parse_match_list([{"id": 1, "slug": "x", "game_version": 2}])
    assert len(rows) == 1 and rows[0]["match_id"] == 1


# ---------------------------------------------------------------------------
# REALIZED['cs2'] extractors (calib pipeline)
# ---------------------------------------------------------------------------


def test_realized_cs2_extractors_read_pre_aggregated_keys():
    stats = {"kills": 34.0, "headshots": 18.0, "kills_map_1": 14.0,
             "headshots_map_1": 7.0, "kills_maps_1_2": 34.0,
             "headshots_maps_1_2": 18.0}
    assert REALIZED["cs2"]["Kills (Map 1)"](stats) == 14.0
    assert REALIZED["cs2"]["Kills (Maps 1-2)"](stats) == 34.0
    assert REALIZED["cs2"]["Headshots (Maps 1-2)"](stats) == 18.0


def test_realized_cs2_extractors_none_on_missing_key_never_zero_fill():
    assert REALIZED["cs2"]["Kills (Maps 1-2)"]({}) is None
    assert REALIZED["cs2"]["Headshots (Maps 1-2)"]({"kills_map_1": 5.0}) is None


def test_realized_for_date_output_feeds_realized_cs2_extractor_end_to_end():
    stats = realized_for_date("2026-07-10", _joined_rows())
    assert REALIZED["cs2"]["Kills (Maps 1-2)"](stats["frozen"]) == 34.0
    assert REALIZED["cs2"]["Headshots (Maps 1-2)"](stats["frozen"]) == 18.0
    assert REALIZED["cs2"]["Kills (Map 1)"](stats["frozen"]) == 14.0


def test_realized_lol_bucket_untouched():
    # Additive change: the LoL bucket must be exactly as before.
    assert set(REALIZED["lol"]) == {
        "Kills (Map 1)", "Kills (Maps 1-2)", "Assists (Maps 1-2)"}
    assert "mlb" in REALIZED and "wnba" in REALIZED


# ---------------------------------------------------------------------------
# No-network guarantee: importing + running the pure path never touches network
# ---------------------------------------------------------------------------


def test_module_does_not_import_requests_at_top_level():
    # requests is imported lazily INSIDE fetch functions, so the module object
    # must carry no top-level `requests` attribute.
    assert not hasattr(cs2, "requests")


def test_pure_parsers_never_call_network(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError("network call attempted from a pure parser")
    monkeypatch.setattr(cs2, "_get", _boom)
    # Exercise the entire pure path; none of it may reach _get.
    rows = _joined_rows()
    assert realized_for_date("2026-07-10", rows)["frozen"]["kills_maps_1_2"] == 34.0
    assert parse_match_list({"results": [{"id": 1, "slug": "x", "game_version": 2}]})


def test_matches_fail_soft_falls_back_to_cache(monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("simulated fetch failure")
    monkeypatch.setattr(cs2, "fetch_cs2_matches", _boom)
    monkeypatch.setattr(cs2, "load_cached_matches", lambda: [{"cached": True}])
    assert cs2.matches("2026-07-10") == [{"cached": True}]
