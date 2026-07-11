import json
from pathlib import Path

from edge.data import prizepicks
from edge.data.prizepicks import parse_projections, fetch_board

FIXTURES = Path(__file__).parent / "fixtures"


def _load_fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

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


def test_fetch_board_retries_partner_host_once_after_429(monkeypatch):
    """partner-api rate-limits back-to-back /projections pulls (Cloudflare
    'Error 1015'); a 429 gets one cooldown-then-retry on the SAME host, and if
    that retry succeeds the legacy host is never touched."""
    calls = []
    sleeps = []

    def fake_get(url, params=None, headers=None, timeout=25):
        calls.append(url)
        if url == prizepicks.PARTNER_API and calls.count(prizepicks.PARTNER_API) == 1:
            return _FakeResponse({}, status_code=429)
        return _FakeResponse(PARTNER_PAYLOAD)

    monkeypatch.setattr(prizepicks.http, "get", fake_get)
    monkeypatch.setattr(prizepicks.time, "sleep", lambda s: sleeps.append(s))
    props = fetch_board(standard_only=True)

    assert calls == [prizepicks.PARTNER_API, prizepicks.PARTNER_API]
    assert sleeps == [prizepicks.RETRY_429_S]
    assert len(props) == 3


def test_fetch_board_falls_back_to_legacy_after_repeated_429(monkeypatch):
    calls = []
    sleeps = []

    def fake_get(url, params=None, headers=None, timeout=25):
        calls.append(url)
        if url == prizepicks.PARTNER_API:
            return _FakeResponse({}, status_code=429)  # rate-limited on both attempts
        return _FakeResponse(PARTNER_PAYLOAD)

    monkeypatch.setattr(prizepicks.http, "get", fake_get)
    monkeypatch.setattr(prizepicks.time, "sleep", lambda s: sleeps.append(s))
    props = fetch_board(standard_only=True)

    assert calls == [prizepicks.PARTNER_API, prizepicks.PARTNER_API, prizepicks.LEGACY_API]
    assert sleeps == [prizepicks.RETRY_429_S]   # only one sleep -- no retry loop
    assert len(props) == 3


# --- WNBA / tennis (multi-sport) --------------------------------------------

def test_wnba_canonical_stats_raw_team_abbr_and_combo_filtered():
    payload = _load_fixture("prizepicks_wnba.json")
    props = parse_projections(payload, league_id="3", standard_only=True, mlb_team_names=False)

    names = {p["player"] for p in props}
    assert "Olivia Miles + Breanna Stewart" not in names       # combo entity dropped
    assert names == {"Breanna Stewart", "Olivia Miles", "Angel Reese"}

    stewart = next(p for p in props if p["player"] == "Breanna Stewart" and p["line"] == 31)
    assert stewart["prop_type"] == "Pts+Rebs+Asts"              # canonical passthrough
    assert stewart["team"] == "NYL"                             # raw abbr, not expanded

    reese = next(p for p in props if p["player"] == "Angel Reese")
    assert reese["team"] == "ATL"                               # NOT 'Atlanta Braves'


def test_wnba_mlb_team_names_true_would_mangle_atl():
    """Documents the exact collision mlb_team_names=False exists to avoid:
    WNBA 'ATL' is the Atlanta Dream, but the MLB full_name table maps it to the
    Atlanta Braves."""
    payload = _load_fixture("prizepicks_wnba.json")
    props = parse_projections(payload, league_id="3", mlb_team_names=True)
    reese = next(p for p in props if p["player"] == "Angel Reese")
    assert reese["team"] == "Atlanta Braves"


def test_tennis_doubles_filtered_solo_players_kept():
    payload = _load_fixture("prizepicks_tennis.json")
    props = parse_projections(payload, league_id="5", standard_only=True, mlb_team_names=False)

    names = {p["player"] for p in props}
    assert "Heliovaara H / Patten H" not in names               # doubles, no combo flag
    assert "Dabrowski G / Stefani L" not in names
    assert names == {"Jannik Sinner", "Alexander Zverev", "Daniel Michalski"}

    sinner = next(p for p in props if p["player"] == "Jannik Sinner")
    assert sinner["prop_type"] == "Aces"
    assert sinner["line"] == 15.5
