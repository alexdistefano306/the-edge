from edge.data.pinnacle import parse_pinnacle_props

# Real live format: the stat parenthetical is followed by a '(must start)'
# settlement qualifier. Parsing the qualifier as the stat was the bug that
# shipped an empty ev_board on every run from 2026-07-08 to 2026-07-10.
MATCHUPS = [
    {"id": 111, "type": "special",
     "special": {"category": "Player Props",
                 "description": "Kevin Gausman (Total Strikeouts)(must start)"},
     "participants": [{"id": 1, "name": "Over"}, {"id": 2, "name": "Under"}]},
    {"id": 222, "type": "matchup"},   # a game, not a prop -> ignored
]
MARKETS = [
    {"matchupId": 111, "prices": [
        {"participantId": 1, "price": -120, "points": 6.5},
        {"participantId": 2, "price": -105, "points": 6.5},
    ]},
]


def test_parse_pinnacle_joins_matchups_to_prices():
    rows = parse_pinnacle_props(MATCHUPS, MARKETS)
    assert rows == [{"book": "pinnacle", "player": "Kevin Gausman",
                     "prop_type": "Strikeouts", "line": 6.5,
                     "over_american": -120, "under_american": -105}]


def test_parse_pinnacle_skips_props_without_prices_or_bad_description():
    rows = parse_pinnacle_props(
        [{"id": 3, "type": "special",
          "special": {"category": "Player Props", "description": "no parens here"},
          "participants": [{"id": 1, "name": "Over"}]}], [])
    assert rows == []


def test_parse_pinnacle_handles_description_without_qualifier():
    mus = [{"id": 111, "type": "special",
            "special": {"category": "Player Props",
                        "description": "Kevin Gausman (Strikeouts)"},
            "participants": [{"id": 1, "name": "Over"}, {"id": 2, "name": "Under"}]}]
    rows = parse_pinnacle_props(mus, MARKETS)
    assert rows[0]["player"] == "Kevin Gausman"
    assert rows[0]["prop_type"] == "Strikeouts"
