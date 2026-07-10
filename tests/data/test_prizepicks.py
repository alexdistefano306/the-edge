from edge.data import prizepicks
from edge.data.prizepicks import parse_projections, fetch_board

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


# --- real-shaped partner-api payload -----------------------------------------
# Trimmed from a live partner-api.prizepicks.com/projections response
# (scratchpad fixture_pp_partner.json): 3 MLB standard projections, same
# data/included envelope as the legacy host — parse_projections is unchanged.
PARTNER_PAYLOAD = {
    "data": [
        {"type": "projection", "id": "13078971",
         "attributes": {"stat_type": "Pitcher Strikeouts", "line_score": 5.5,
                        "odds_type": "standard", "is_live": False},
         "relationships": {"league": {"data": {"type": "league", "id": "2"}},
                           "new_player": {"data": {"type": "new_player", "id": "205334"}}}},
        {"type": "projection", "id": "13078972",
         "attributes": {"stat_type": "Pitcher Strikeouts", "line_score": 5,
                        "odds_type": "standard", "is_live": False},
         "relationships": {"league": {"data": {"type": "league", "id": "2"}},
                           "new_player": {"data": {"type": "new_player", "id": "310563"}}}},
        {"type": "projection", "id": "13077282",
         "attributes": {"stat_type": "Pitches Thrown", "line_score": 94.5,
                        "odds_type": "standard", "is_live": False},
         "relationships": {"league": {"data": {"type": "league", "id": "2"}},
                           "new_player": {"data": {"type": "new_player", "id": "68133"}}}},
    ],
    "included": [
        {"type": "new_player", "id": "205334",
         "attributes": {"display_name": "Jack Flaherty", "team": "DET", "team_name": "Tigers",
                        "league": "MLB", "league_id": 2}},
        {"type": "new_player", "id": "310563",
         "attributes": {"display_name": "Brandon Sproat", "team": "MIL", "team_name": "Brewers",
                        "league": "MLB", "league_id": 2}},
        {"type": "new_player", "id": "68133",
         "attributes": {"display_name": "Aaron Nola", "team": "PHI", "team_name": "Phillies",
                        "league": "MLB", "league_id": 2}},
    ],
    "links": {},
    "meta": {},
}


def test_parse_partner_payload_real_shape():
    """parse_projections handles the partner-api payload shape unchanged."""
    props = parse_projections(PARTNER_PAYLOAD, standard_only=True)
    assert len(props) == 3
    by_player = {p["player"]: p for p in props}
    assert set(by_player) == {"Jack Flaherty", "Brandon Sproat", "Aaron Nola"}

    flaherty = by_player["Jack Flaherty"]
    assert flaherty["prop_type"] == "Strikeouts"       # 'Pitcher Strikeouts' -> canonical
    assert flaherty["line"] == 5.5
    assert flaherty["team"] == "Detroit Tigers"
    assert flaherty["platform"] == "PrizePicks"

    nola = by_player["Aaron Nola"]
    assert nola["prop_type"] == "Pitches Thrown"
    assert nola["line"] == 94.5
    assert nola["team"] == "Philadelphia Phillies"


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code != 200:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def test_fetch_board_tries_partner_host_first(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=25):
        calls.append(url)
        return _FakeResponse(PARTNER_PAYLOAD)

    monkeypatch.setattr(prizepicks.http, "get", fake_get)
    props = fetch_board(standard_only=True)

    assert calls == [prizepicks.PARTNER_API]   # only the partner host was hit
    assert len(props) == 3


def test_fetch_board_falls_back_to_legacy_host_on_partner_failure(monkeypatch):
    calls = []

    def fake_get(url, params=None, headers=None, timeout=25):
        calls.append(url)
        if url == prizepicks.PARTNER_API:
            return _FakeResponse({}, status_code=403)   # simulates the DataDome wall
        return _FakeResponse(PARTNER_PAYLOAD)

    monkeypatch.setattr(prizepicks.http, "get", fake_get)
    props = fetch_board(standard_only=True)

    assert calls == [prizepicks.PARTNER_API, prizepicks.LEGACY_API]  # one attempt each
    assert len(props) == 3
