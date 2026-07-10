from edge.data.fanduel import parse_fd_props, fetch_fd_props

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
    assert rows and rows[0]["player"] == "Kevin Gausman"
    event_params = [p for u, p in calls if u.endswith("event-page")]
    assert event_params and all(p.get("tab") == "pitcher-props" for p in event_params)
