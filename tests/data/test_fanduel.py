from edge.data.fanduel import parse_fd_props, fetch_fd_props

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
