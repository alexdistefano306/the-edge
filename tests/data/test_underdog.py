import json
from pathlib import Path

from edge.data import underdog
from edge.data.underdog import parse_over_unders

FIXTURES = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

PAYLOAD = {
    "players": [
        {"id": "pl1", "first_name": "Tarik", "last_name": "Skubal",
         "sport_id": "MLB", "team_id": "tDET"},
        {"id": "pl2", "first_name": "Lionel", "last_name": "Messi",
         "sport_id": "FIFA", "team_id": "tARG"},
    ],
    "appearances": [
        {"id": "a1", "player_id": "pl1", "team_id": "tDET", "match_id": "g1"},
        {"id": "a2", "player_id": "pl2", "team_id": "tARG", "match_id": "g2"},
    ],
    "games": [
        {"id": "g1", "matchup_text": "NYY @ DET",
         "home_team_id": "tDET", "away_team_id": "tNYY"},
    ],
    "over_under_lines": [
        {"stat_value": 6.5, "over_under": {"category": "player_prop",
         "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}}},
        {"stat_value": 3.5, "over_under": {"category": "player_prop",
         "appearance_stat": {"appearance_id": "a2", "display_stat": "Shots Attempted"}}},
    ],
}


def test_filters_to_mlb_and_resolves_player():
    props = parse_over_unders(PAYLOAD)
    assert len(props) == 1            # Messi (FIFA) excluded
    p = props[0]
    assert p["player"] == "Tarik Skubal"
    assert p["prop_type"] == "Strikeouts"
    assert p["line"] == 6.5
    assert p["platform"] == "Underdog"


def test_team_and_opponent_from_matchup():
    p = parse_over_unders(PAYLOAD)[0]
    # appearance team tDET == game home_team_id -> team is DET (home), opp NYY (away)
    assert p["team"] == "Detroit Tigers"
    assert p["opponent"] == "New York Yankees"


PAYLOAD_WITH_ODDS = {
    "players": [{"id": "pl1", "first_name": "Framber", "last_name": "Valdez",
                 "sport_id": "MLB", "team_id": "tHOU"}],
    "appearances": [{"id": "a1", "player_id": "pl1", "team_id": "tHOU", "match_id": "g1"}],
    "games": [{"id": "g1", "matchup_text": "HOU @ SEA",
               "home_team_id": "tSEA", "away_team_id": "tHOU"}],
    "over_under_lines": [
        {"stat_value": 4.5,
         "over_under": {"category": "player_prop",
                        "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}},
         "options": [
             {"choice": "higher", "american_price": "-157", "payout_multiplier": "0.82"},
             {"choice": "lower", "american_price": "115", "payout_multiplier": "1.03"},
         ]},
    ],
}


def test_extracts_per_side_odds():
    p = parse_over_unders(PAYLOAD_WITH_ODDS)[0]
    assert p["player"] == "Framber Valdez"
    assert p["odds"]["over"] == {"american": -157, "multiplier": 0.82}
    assert p["odds"]["under"] == {"american": 115, "multiplier": 1.03}


def test_odds_is_none_when_no_options():
    # The original PAYLOAD has no options -> odds is None, nothing breaks.
    p = parse_over_unders(PAYLOAD)[0]
    assert p["odds"] is None


from edge.data.underdog import parse_live_lines


def _live_payload():
    return {
        "players": [{"id": "p1", "sport_id": "MLB", "first_name": "Kevin", "last_name": "Gausman"},
                    {"id": "p2", "sport_id": "MLB", "first_name": "Riley", "last_name": "Greene"}],
        "appearances": [{"id": "a1", "player_id": "p1", "match_id": 9, "team_id": "t1"},
                        {"id": "a2", "player_id": "p2", "match_id": 9, "team_id": "t2"}],
        "games": [{"id": 9, "matchup_text": "TOR @ DET", "home_team_id": "t2", "away_team_id": "t1"}],
        "over_under_lines": [
            # Real UD shape: the live flag is `line["live_event"]`, not inside over_under.
            {"stat_value": 7.5, "live_event": True, "live_event_stat": "strikeouts",
             "over_under": {"category": "player_prop",
                "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}},
             "options": [{"choice": "higher", "american_price": -110, "payout_multiplier": 1.0},
                         {"choice": "lower", "american_price": -120, "payout_multiplier": 1.0}]},
            {"stat_value": 1.5, "live_event": False,
             "over_under": {"category": "player_prop",
                "appearance_stat": {"appearance_id": "a2", "display_stat": "Total Bases"}},
             "options": [{"choice": "higher", "american_price": -130, "payout_multiplier": 1.0}]},
        ],
    }


def test_parse_live_lines_keeps_only_live_flagged_entries():
    live = parse_live_lines(_live_payload())
    assert len(live) == 1
    assert live[0]["player"] == "Kevin Gausman"
    assert live[0]["line"] == 7.5
    assert live[0]["live"] is True
    assert live[0]["odds"]["over"]["american"] == -110


def test_parse_over_unders_still_returns_everything_without_live_marker():
    allp = parse_over_unders(_live_payload())
    assert len(allp) == 2
    assert all("live" not in p for p in allp)


# --- WNBA / tennis (multi-sport) --------------------------------------------

def test_wnba_sport_id_filter_and_canonical_stats():
    payload = _load_fixture("underdog_wnba.json")
    assert parse_over_unders(payload, sport_id="MLB") == []   # wrong sport_id -> nothing joins

    props = parse_over_unders(payload, sport_id="WNBA", mlb_team_names=False)
    assert len(props) == 4
    assert {p["player"] for p in props} == {"A'ja Wilson", "Sabrina Ionescu", "Angel Reese"}

    pts_rebs = next(p for p in props if p["prop_type"] == "Pts+Rebs")   # 'Points + Rebounds' -> canonical
    assert pts_rebs["player"] == "A'ja Wilson"
    assert pts_rebs["line"] == 35.5


def test_wnba_matchup_text_null_falls_back_to_game_title():
    """WNBA quirk: game.matchup_text is null; the 'AWAY @ HOME' string lives in
    game.title instead. Must not regress."""
    props = parse_over_unders(_load_fixture("underdog_wnba.json"), sport_id="WNBA", mlb_team_names=False)
    reese = next(p for p in props if p["player"] == "Angel Reese")
    assert reese["team"] == "ATL"        # home, from title "POR @ ATL"
    assert reese["opponent"] == "POR"    # away


def test_wnba_raw_team_abbr_when_mlb_team_names_false():
    props = parse_over_unders(_load_fixture("underdog_wnba.json"), sport_id="WNBA", mlb_team_names=False)
    reese = next(p for p in props if p["player"] == "Angel Reese")
    assert reese["team"] == "ATL"   # NOT 'Atlanta Braves' -- full_name's MLB table would mangle this


def test_tennis_solo_game_opponent_resolved_both_directions():
    """SoloGame appearances have no team_id; match_id resolves into
    payload['solo_games'] (home_player_id/name + away_player_id/name), not
    payload['games']. team is always None; opponent is the other player."""
    props = parse_over_unders(_load_fixture("underdog_tennis.json"), sport_id="TENNIS", mlb_team_names=False)

    sinner = next(p for p in props if p["player"] == "Jannik Sinner" and p["prop_type"] == "Aces")
    zverev = next(p for p in props if p["player"] == "Alexander Zverev")

    assert sinner["team"] is None
    assert sinner["opponent"] == "(2) Alexander Zverev"

    assert zverev["team"] is None
    assert zverev["opponent"] == "(1) Jannik Sinner"


def test_tennis_canonical_stat_and_second_match():
    props = parse_over_unders(_load_fixture("underdog_tennis.json"), sport_id="TENNIS", mlb_team_names=False)

    sinner_games = next(p for p in props if p["player"] == "Jannik Sinner" and p["line"] == 38.5)
    assert sinner_games["prop_type"] == "Total Games"    # 'Games Played' -> canonical

    noskova = next(p for p in props if p["player"] == "Linda Noskova")
    assert noskova["prop_type"] == "Games Won"
    assert noskova["team"] is None
    assert noskova["opponent"] == "(10) Karolina Muchova"   # away player, opponent is home


def test_fetch_board_uses_fetch_payload_then_parses_mlb(monkeypatch):
    calls = []

    def fake_fetch_payload():
        calls.append("called")
        return PAYLOAD   # module-level MLB fixture defined above

    monkeypatch.setattr(underdog, "fetch_payload", fake_fetch_payload)
    props = underdog.fetch_board()

    assert calls == ["called"]
    assert len(props) == 1
    assert props[0]["player"] == "Tarik Skubal"


def test_fetch_payload_hits_the_v5_url_and_returns_raw_json(monkeypatch):
    seen = {}

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"players": [], "_marker": "raw-v5"}

    def fake_get(url, headers=None, timeout=25):
        seen["url"] = url
        return _Resp()

    monkeypatch.setattr(underdog.requests, "get", fake_get)
    payload = underdog.fetch_payload()

    assert seen["url"] == underdog.API_V5
    assert payload == {"players": [], "_marker": "raw-v5"}
