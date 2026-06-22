from edge.data.underdog import parse_over_unders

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
