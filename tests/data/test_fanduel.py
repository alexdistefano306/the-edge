from edge.data.fanduel import parse_fd_props

EVENT = {"attachments": {"markets": {
    "m1": {"marketName": "Kevin Gausman - Strikeouts", "runners": [
        {"runnerName": "Over", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -130}}},
        {"runnerName": "Under", "handicap": 6.5,
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": 100}}},
    ]},
    "m2": {"marketName": "Moneyline", "runners": [
        {"runnerName": "Detroit Tigers",
         "winRunnerOdds": {"americanDisplayOdds": {"americanOdds": -150}}},
    ]},
}}}


def test_parse_fd_props_normalizes_player_dash_stat_markets():
    rows = parse_fd_props(EVENT)
    assert rows == [{"book": "fanduel", "player": "Kevin Gausman",
                     "prop_type": "Strikeouts", "line": 6.5,
                     "over_american": -130, "under_american": 100}]


def test_parse_fd_props_ignores_non_prop_markets_and_empty():
    assert parse_fd_props({}) == []
    assert all(r["player"] != "Detroit Tigers" for r in parse_fd_props(EVENT))
