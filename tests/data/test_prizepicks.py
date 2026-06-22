from edge.data.prizepicks import parse_projections

PAYLOAD = {
    "data": [
        {"type": "projection",
         "relationships": {"league": {"data": {"id": "2"}},
                           "new_player": {"data": {"id": "p1"}}},
         "attributes": {"stat_type": "Pitcher Strikeouts", "line_score": 6.5,
                        "odds_type": "standard", "is_live": False}},
        {"type": "projection",
         "relationships": {"league": {"data": {"id": "2"}},
                           "new_player": {"data": {"id": "p2"}}},
         "attributes": {"stat_type": "Hits", "line_score": 0.5,
                        "odds_type": "demon", "is_live": False}},
        {"type": "projection",
         "relationships": {"league": {"data": {"id": "7"}},
                           "new_player": {"data": {"id": "p3"}}},
         "attributes": {"stat_type": "Points", "line_score": 20.5,
                        "odds_type": "standard", "is_live": False}},
    ],
    "included": [
        {"type": "new_player", "id": "p1", "attributes": {"display_name": "Tarik Skubal", "team": "DET"}},
        {"type": "new_player", "id": "p2", "attributes": {"display_name": "Aaron Judge", "team": "NYY"}},
        {"type": "new_player", "id": "p3", "attributes": {"display_name": "LeBron James", "team": "LAL"}},
    ],
}


def test_standard_only_filters_to_mlb_standard():
    props = parse_projections(PAYLOAD, standard_only=True)
    assert len(props) == 1
    p = props[0]
    assert p["player"] == "Tarik Skubal"
    assert p["prop_type"] == "Strikeouts"      # 'Pitcher Strikeouts' -> canonical
    assert p["team"] == "Detroit Tigers"       # abbreviation expanded
    assert p["line"] == 6.5
    assert p["platform"] == "PrizePicks"


def test_non_standard_included_when_allowed_but_other_leagues_excluded():
    props = parse_projections(PAYLOAD, standard_only=False)
    players = {p["player"] for p in props}
    assert players == {"Tarik Skubal", "Aaron Judge"}  # both MLB; NBA (league 7) excluded
