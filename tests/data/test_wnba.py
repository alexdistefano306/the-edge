"""WNBA box scores for dispersion calibration + Task W1 data extensions
(season aggregation, injuries, game-line odds). Parsers are pure and
fixture-tested; fixtures are trimmed REAL ESPN payloads (see each fixture's
`_provenance`/docstring note for exact capture details) except one clearly
marked reconstruction in scoreboard_odds.json (an away-favorite game, added
because both real games that day had the home team favored)."""
import json
from pathlib import Path

import pytest

from edge.data.wnba import (
    RECENT_WINDOW,
    parse_boxscore_stats,
    recent_minutes,
    reduce_season_games,
    parse_injuries,
    parse_game_lines,
)

FIXTURE = Path(__file__).parent / "fixtures" / "wnba_boxscore.json"
FULL_FIXTURES = Path(__file__).parent.parent / "fixtures" / "wnba"
BOX_FULL = FULL_FIXTURES / "box_full.json"
SCOREBOARD_ODDS = FULL_FIXTURES / "scoreboard_odds.json"
INJURIES = FULL_FIXTURES / "injuries.json"

ALL_STAT_KEYS = {"points", "rebounds", "assists", "threes", "minutes",
                  "steals", "blocks", "turnovers", "personalFouls", "starter"}


def _load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _stats():
    return parse_boxscore_stats(_load(FIXTURE))


def _full_stats():
    return parse_boxscore_stats(_load(BOX_FULL))


# ---- existing small fixture: legacy 4-stat coverage stays green -----------


def test_parse_boxscore_stats_yields_name_keyed_counting_stats():
    stats = _stats()
    assert stats, "fixture must yield at least one player"
    one = next(iter(stats.values()))
    assert set(one) == ALL_STAT_KEYS
    assert all(k == k.lower().strip() for k in stats)


def test_parse_boxscore_stats_skips_dnp_players():
    # ESPN summary marks a scratch with didNotPlay:true and an empty stats:[].
    # (`reason` is NOT the marker -- it reads "COACH'S DECISION" even for players
    # who logged minutes, so we key off didNotPlay/empty-stats.) Gabby Williams is
    # the fixture's DNP (BACK INJURY); grading her as a 0 would bias the c fit down.
    stats = _stats()
    assert "gabby williams" not in stats


def test_parse_boxscore_stats_reads_both_teams_and_splits_threes():
    # Both team blocks parse; 3PT is "made-attempted", so threes = made only.
    stats = _stats()
    assert stats["kayla thornton"]["points"] == 2
    assert stats["kayla thornton"]["rebounds"] == 4
    assert stats["kayla thornton"]["assists"] == 0
    assert stats["kayla thornton"]["threes"] == 0
    assert stats["aaliyah edwards"]["points"] == 11
    assert stats["aaliyah edwards"]["rebounds"] == 2
    assert stats["aaliyah edwards"]["threes"] == 1
    assert stats["diamond miller"]["threes"] == 1   # "1-3" -> 1 made
    assert len(stats) == 4   # 2 played per team, DNP dropped


# ---- Task W1: extended per-game columns (box_full.json, richer real game) --


def test_parse_boxscore_stats_yields_full_column_set():
    stats = _full_stats()
    assert stats, "fixture must yield at least one player"
    for row in stats.values():
        assert set(row) == ALL_STAT_KEYS


def test_parse_boxscore_stats_starter_flag_true_and_false():
    stats = _full_stats()
    # Kayla Thornton is a listed starter; Laeticia Amihere is a played bench player.
    assert stats["kayla thornton"]["starter"] is True
    assert stats["laeticia amihere"]["starter"] is False


def test_parse_boxscore_stats_minutes_steals_blocks_turnovers_fouls():
    stats = _full_stats()
    row = stats["veronica burton"]
    # box score line: MIN 33, STL 1, BLK 2, TO 1, PF 4 (see fixture stats array).
    assert row["minutes"] == 33.0
    assert row["steals"] == 1
    assert row["blocks"] == 2
    assert row["turnovers"] == 1
    assert row["personalFouls"] == 4
    assert row["points"] == 17
    assert row["rebounds"] == 3
    assert row["assists"] == 6
    assert row["threes"] == 1   # "1-3" -> made only


def test_parse_boxscore_stats_drops_all_dnps_both_teams():
    stats = _full_stats()
    # 7 real DNPs across both teams in this game (3 GS, 4 CON).
    for dnp in ("gabby williams", "ashten prechtel", "miela sowah",
                "aneesah morrow", "brittney griner", "saniya rivers",
                "ashlon jackson"):
        assert dnp not in stats
    assert len(stats) == 21   # 11 GS + 10 CON played


def test_parse_boxscore_stats_handles_diacritics_stripped_name():
    # ESPN strips the Lithuanian "Justė Jocytė" to ASCII "Juste Jocyte" --
    # the documented join-miss risk if a book keeps the accented spelling.
    stats = _full_stats()
    assert "juste jocyte" in stats
    assert stats["juste jocyte"]["minutes"] == 2.0


# ---- Task W1: pure season-to-date reducer ----------------------------------


def test_reduce_season_games_sums_across_games():
    games = [
        {"points": 10, "rebounds": 4, "assists": 2, "threes": 1, "minutes": 20.0,
         "steals": 1, "blocks": 0, "turnovers": 2, "personalFouls": 1, "starter": True},
        {"points": 16, "rebounds": 6, "assists": 3, "threes": 2, "minutes": 30.0,
         "steals": 2, "blocks": 1, "turnovers": 1, "personalFouls": 2, "starter": True},
    ]
    out = reduce_season_games(games)
    assert out["points"] == {"count": 26, "minutes_played": 50.0, "games": 2}
    assert out["rebounds"] == {"count": 10, "minutes_played": 50.0, "games": 2}
    assert out["assists"] == {"count": 5, "minutes_played": 50.0, "games": 2}
    assert out["threes"] == {"count": 3, "minutes_played": 50.0, "games": 2}
    assert out["steals"] == {"count": 3, "minutes_played": 50.0, "games": 2}
    assert out["blocks"] == {"count": 1, "minutes_played": 50.0, "games": 2}
    assert out["turnovers"] == {"count": 3, "minutes_played": 50.0, "games": 2}
    assert out["personalFouls"] == {"count": 3, "minutes_played": 50.0, "games": 2}


def test_reduce_season_games_never_receives_dnps():
    # By contract, DNPs are already dropped by parse_boxscore_stats before a
    # caller builds this list -- reduce_season_games trusts that and never
    # zero-fills a missing game. An empty list is the well-defined base case.
    out = reduce_season_games([])
    assert out["points"] == {"count": 0, "minutes_played": 0.0, "games": 0}


def test_reduce_season_games_real_fixture_rows_end_to_end():
    # Pull two real per-game rows straight out of the fixture and confirm the
    # reducer's sums match hand addition -- exercises the pure-reducer/parser
    # boundary the task calls out explicitly.
    stats = _full_stats()
    games = [stats["kayla thornton"], stats["cecilia zandalasini"]]
    out = reduce_season_games(games)
    assert out["points"]["count"] == 2 + 4
    assert out["points"]["minutes_played"] == 13.0 + 17.0
    assert out["points"]["games"] == 2


# ---- recent-minutes window (mid-season role re-projection) -----------------


def test_recent_minutes_last_n_mean_and_count():
    # 7 games; default window RECENT_WINDOW=5 -> mean of the LAST 5 minutes.
    games = [{"minutes": m} for m in (10.0, 10.0, 24.0, 26.0, 28.0, 30.0, 32.0)]
    mean, used = recent_minutes(games)
    assert used == RECENT_WINDOW == 5
    assert mean == pytest.approx((24.0 + 26.0 + 28.0 + 30.0 + 32.0) / 5)


def test_recent_minutes_fewer_than_window_uses_all_games():
    games = [{"minutes": 20.0}, {"minutes": 30.0}]
    mean, used = recent_minutes(games)
    assert used == 2
    assert mean == pytest.approx(25.0)


def test_recent_minutes_empty_is_none():
    assert recent_minutes([]) == (None, 0)


def test_recent_minutes_ordering_last_games_win():
    # Same minutes values, opposite order: the window keys off the TAIL, so a
    # riser (low->high) reads high and a fader (high->low) reads low.
    riser = [{"minutes": m} for m in (8.0, 9.0, 10.0, 27.0, 29.0)]
    fader = [{"minutes": m} for m in (29.0, 27.0, 10.0, 9.0, 8.0)]
    # window = 3 to isolate the tail from the shared full-list mean.
    assert recent_minutes(riser, n=3)[0] == pytest.approx((10.0 + 27.0 + 29.0) / 3)
    assert recent_minutes(fader, n=3)[0] == pytest.approx((10.0 + 9.0 + 8.0) / 3)
    assert recent_minutes(riser, n=3)[0] > recent_minutes(fader, n=3)[0]


def test_recent_minutes_missing_minutes_key_treated_as_zero():
    games = [{"minutes": 20.0}, {}, {"minutes": 10.0}]
    mean, used = recent_minutes(games, n=3)
    assert used == 3
    assert mean == pytest.approx((20.0 + 0.0 + 10.0) / 3)


# ---- Task W1: game-line odds (scoreboard) ----------------------------------


def _lines():
    return parse_game_lines(_load(SCOREBOARD_ODDS))


def test_parse_game_lines_home_favorite_sign_and_total():
    lines = _lines()
    # Real game: ATL (home) -8.5, LA (away) +8.5, total 181.5.
    atl, la = lines["Atlanta Dream"], lines["Los Angeles Sparks"]
    assert atl["proj_margin"] == -8.5          # favorite -> negative
    assert la["proj_margin"] == 8.5            # underdog -> positive
    assert atl["implied_team_total"] == pytest.approx(95.0)
    assert la["implied_team_total"] == pytest.approx(86.5)
    assert atl["implied_team_total"] + la["implied_team_total"] == pytest.approx(181.5)


def test_parse_game_lines_second_real_game():
    lines = _lines()
    # Real game: MIN (home) -12.5, PHX (away) +12.5, total 168.5.
    mn, phx = lines["Minnesota Lynx"], lines["Phoenix Mercury"]
    assert mn["proj_margin"] == -12.5
    assert phx["proj_margin"] == 12.5
    assert mn["implied_team_total"] == pytest.approx(90.5)
    assert phx["implied_team_total"] == pytest.approx(78.0)


def test_parse_game_lines_away_favorite_sign_flip():
    # Reconstructed case: CHI (away) favored by 6.5 over CON (home), total 165.5.
    # ESPN's raw `spread` is home-referenced (+6.5, CON is the underdog), so the
    # parser must flip the sign for the away team to keep "favorite negative".
    lines = _lines()
    con, chi = lines["Connecticut Sun"], lines["Chicago Sky"]
    assert con["proj_margin"] == 6.5           # home underdog -> positive
    assert chi["proj_margin"] == -6.5          # away favorite -> negative
    assert con["implied_team_total"] == pytest.approx(79.5)
    assert chi["implied_team_total"] == pytest.approx(86.0)


def test_parse_game_lines_skips_events_without_odds():
    payload = {"events": [{"competitions": [{
        "competitors": [
            {"homeAway": "home", "team": {"displayName": "Team A"}},
            {"homeAway": "away", "team": {"displayName": "Team B"}},
        ],
        "odds": [],
    }]}]}
    assert parse_game_lines(payload) == {}


# ---- Task W1: injuries ------------------------------------------------------


def _injuries(as_of_date=None):
    return parse_injuries(_load(INJURIES), as_of_date)


def test_parse_injuries_yields_team_keyed_rows():
    inj = _injuries("2026-07-13")
    assert "Atlanta Dream" in inj
    names = {row["player"] for row in inj["Atlanta Dream"]}
    assert names == {"Jaylyn Sherrod", "Indya Nivar", "Angel Reese", "Brionna Jones"}
    reese = next(r for r in inj["Atlanta Dream"] if r["player"] == "Angel Reese")
    assert reese["status"] == "Day-To-Day"
    assert reese["return_date"] == "2026-07-13"


def test_parse_injuries_as_of_date_drops_later_reports():
    # Cutting off at 2026-07-12 drops every Atlanta report filed on 07-13
    # (Sherrod, Nivar) and the entire Connecticut Sun block (all filed 07-13).
    inj = _injuries("2026-07-12")
    names = {row["player"] for row in inj["Atlanta Dream"]}
    assert names == {"Angel Reese", "Brionna Jones"}
    assert "Connecticut Sun" not in inj


def test_parse_injuries_none_as_of_date_keeps_everything():
    inj = _injuries(None)
    assert len(inj["Atlanta Dream"]) == 4
    assert len(inj["Connecticut Sun"]) == 3
