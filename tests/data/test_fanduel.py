import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from edge.data.fanduel import (
    parse_fd_props, parse_fd_player_line_markets, fetch_fd_props, _select_event_ids,
)

FIX = Path(__file__).parent / "fixtures"

# Real FanDuel format (trimmed from a live pitcher-props event page): runner
# names are PLAYER-PREFIXED ('Shota Imanaga Over'), not bare 'Over'/'Under'.
# 'Alt …' markets are one-sided milestone ladders with no O/U pair.
EVENT = {"attachments": {"markets": {
    "m_alt": {"marketName": "Shota Imanaga - Alt Strikeouts", "runners": [
        {"runnerName": "Shota Imanaga 3+ Strikeouts", "handicap": 0,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -3000}}},
        {"runnerName": "Shota Imanaga 4+ Strikeouts", "handicap": 0,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -700}}},
    ]},
    "m_greene": {"marketName": "Hunter Greene - Strikeouts", "runners": [
        {"runnerName": "Hunter Greene Over", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": 100}}},
        {"runnerName": "Hunter Greene Under", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -128}}},
    ]},
    "m_imanaga": {"marketName": "Shota Imanaga - Strikeouts", "runners": [
        {"runnerName": "Shota Imanaga Over", "handicap": 5.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -115}}},
        {"runnerName": "Shota Imanaga Under", "handicap": 5.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -111}}},
    ]},
    "m_ml": {"marketName": "Moneyline", "runners": [
        {"runnerName": "Chicago Cubs", "handicap": 0,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -110}}},
        {"runnerName": "Cincinnati Reds", "handicap": 0,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -106}}},
    ]},
}}}


def test_parse_fd_props_normalizes_player_prefixed_over_under_runners():
    rows = parse_fd_props(EVENT)
    # Two two-sided pitcher-K markets survive; Alt + Moneyline are dropped.
    assert len(rows) == 2
    by_player = {r["player"]: r for r in rows}
    assert by_player["Shota Imanaga"] == {
        "book": "fanduel", "player": "Shota Imanaga", "prop_type": "Strikeouts",
        "line": 5.5, "over_american": -115, "under_american": -111}
    assert by_player["Hunter Greene"] == {
        "book": "fanduel", "player": "Hunter Greene", "prop_type": "Strikeouts",
        "line": 6.5, "over_american": 100, "under_american": -128}


def test_parse_fd_props_drops_alt_milestone_markets():
    # 'Alt Strikeouts' is a one-sided milestone ladder — must be dropped.
    rows = parse_fd_props(EVENT)
    assert all(r["prop_type"] != "Alt Strikeouts" for r in rows)
    alt_only = {"attachments": {"markets": {"m_alt": EVENT["attachments"]["markets"]["m_alt"]}}}
    assert parse_fd_props(alt_only) == []


def test_parse_fd_props_ignores_non_prop_markets_and_empty():
    assert parse_fd_props({}) == []
    # Moneyline has no ' - ' and its runners never end in over/under.
    assert all(r["player"] not in ("Chicago Cubs", "Cincinnati Reds")
               for r in parse_fd_props(EVENT))


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def test_fetch_fd_props_requests_pitcher_props_tab(monkeypatch):
    # The default event page carries no player-prop markets — the fetch must ask
    # for the pitcher-props tab or FD ships ok=true with zero props forever.
    calls = []

    def fake_get(url, params=None, **kwargs):
        calls.append((url, params or {}))
        if url.endswith("content-managed-page"):
            return _Resp({"attachments": {"events": {"35805199": {}}}})
        return _Resp(EVENT)

    monkeypatch.setattr("edge.data.fanduel.requests.get", fake_get)
    rows = fetch_fd_props()
    assert rows and {r["player"] for r in rows} == {"Shota Imanaga", "Hunter Greene"}
    event_params = [p for u, p in calls if u.endswith("event-page")]
    assert event_params and all(p.get("tab") == "pitcher-props" for p in event_params)


# --------------------------------------------------------------------------- #
# WNBA: same '<Player> - <Stat>' shape as MLB -> existing parser (real fixture) #
# --------------------------------------------------------------------------- #

def _fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_wnba_event_parses_via_existing_dash_stat_parser():
    rows = parse_fd_props(_fixture("fanduel_wnba_event.json"))
    by = {(r["player"], r["prop_type"]): r for r in rows}
    # Full-game Points parse with the line off the runner handicap.
    stew = by[("Breanna Stewart", "Points")]
    assert stew["line"] == 19.5 and stew["book"] == "fanduel"
    assert stew["over_american"] == -110 and stew["under_american"] == -118
    assert ("Kayla McBride", "Points") in by
    # Combos canonicalize PP-style.
    assert ("Breanna Stewart", "Pts+Rebs+Asts") in by
    assert ("Sabrina Ionescu", "Rebs+Asts") in by


def test_wnba_drops_milestone_ladders_and_game_markets():
    rows = parse_fd_props(_fixture("fanduel_wnba_event.json"))
    # 'To Score 15+ Points' and 'Moneyline' have no ' - ' -> not player O/U pairs.
    assert all("To Score" not in r["prop_type"] for r in rows)
    assert all(r["prop_type"] != "Moneyline" for r in rows)
    # '1st Qtr Points' HAS a ' - ' and O/U runners, so it survives — but as a
    # DISTINCT prop_type, never conflated with full-game 'Points'.
    miles = [r for r in rows if r["player"] == "Olivia Miles"]
    assert miles and all(r["prop_type"] == "1st Qtr Points" for r in miles)


# --------------------------------------------------------------------------- #
# Tennis: '<Player> <Stat> <line>' shape (no ' - ') -> the player-line parser    #
# --------------------------------------------------------------------------- #

def test_tennis_parser_extracts_player_stat_and_line():
    rows = parse_fd_player_line_markets(_fixture("fanduel_tennis_event.json"))
    by = {(r["player"], r["prop_type"]): r for r in rows}
    # 'Jannik Sinner Total Games 20.5' -> player/stat/line off the market name
    # (runner handicap is 0 here, not the line).
    games = by[("Jannik Sinner", "Total Games")]
    assert games["line"] == 20.5 and games["book"] == "fanduel"
    assert games["over_american"] == -122 and games["under_american"] == -110
    # 'Total Double Faults' canonicalizes to 'Double Faults'.
    df = by[("Jannik Sinner", "Double Faults")]
    assert df["line"] == 2.5
    assert by[("Alexander Zverev", "Total Games")]["line"] == 17.5
    assert by[("Alexander Zverev", "Double Faults")]["line"] == 3.5
    assert len(rows) == 4  # exactly the two-sided player O/U markets


def test_tennis_parser_excludes_yesno_ladder_and_moneyline_junk():
    rows = parse_fd_player_line_markets(_fixture("fanduel_tennis_event.json"))
    stats = {r["prop_type"] for r in rows}
    # None of the non-O/U junk on the same tab leaks through.
    assert stats <= {"Total Games", "Double Faults"}
    assert all("to win at least one set" not in str(r) for r in rows)
    assert all(r["player"] not in ("Jannik Sinner Yes", "Jannik Sinner No") for r in rows)


def test_tennis_parser_anchors_on_known_stats_only():
    # A stat we didn't ask for is left alone even if the shape matches.
    only = parse_fd_player_line_markets(
        _fixture("fanduel_tennis_event.json"), stats=("Total Double Faults",))
    assert {r["prop_type"] for r in only} == {"Double Faults"}


# --------------------------------------------------------------------------- #
# Event selection: competitionId + openDate window filtering                    #
# --------------------------------------------------------------------------- #

def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def test_select_event_ids_filters_by_competition():
    events = {
        "1": {"competitionId": 11295025, "openDate": "2026-07-11T17:00:00.000Z"},  # WNBA
        "2": {"competitionId": 99999999, "openDate": "2026-07-11T17:00:00.000Z"},  # Summer League
        "3": {"competitionId": "11295025", "openDate": "2026-07-11T17:00:00.000Z"},  # str id
    }
    assert _select_event_ids(events, competition_ids=(11295025,)) == [1, 3]
    # No filter -> every event.
    assert _select_event_ids(events) == [1, 2, 3]


def test_select_event_ids_bounds_by_within_hours():
    now = datetime(2026, 7, 11, 12, 0, tzinfo=timezone.utc)
    events = {
        "10": {"competitionId": 1, "openDate": _iso(now + timedelta(hours=2))},   # soon -> keep
        "20": {"competitionId": 1, "openDate": _iso(now + timedelta(hours=50))},  # far -> drop
        "30": {"competitionId": 1, "openDate": _iso(now - timedelta(hours=1))},   # in-play -> keep
    }
    ids = _select_event_ids(events, within_hours=26, now=now)
    assert ids == [10, 30]


def test_fetch_fd_props_routes_tennis_style_and_filters_events(monkeypatch):
    now = datetime.now(timezone.utc)
    listing = {"attachments": {"events": {
        "35810240": {"competitionId": 12597512, "openDate": _iso(now + timedelta(hours=3))},
        "35810999": {"competitionId": 12597512, "openDate": _iso(now + timedelta(hours=99))},
    }}}
    tennis_event = _fixture("fanduel_tennis_event.json")
    seen = []

    def fake_get(url, params=None, **kwargs):
        params = params or {}
        if url.endswith("content-managed-page"):
            return _Resp(listing)
        seen.append(params.get("eventId"))
        return _Resp(tennis_event)

    monkeypatch.setattr("edge.data.fanduel.requests.get", fake_get)
    rows = fetch_fd_props(event_type=2, tabs=("player-markets",),
                          competition_ids=(12597512,),
                          market_style="player-line-in-name", within_hours=26)
    # Only the within-window event was pulled; tennis parser produced its rows.
    assert seen == [35810240]
    assert rows and {r["prop_type"] for r in rows} == {"Total Games", "Double Faults"}
