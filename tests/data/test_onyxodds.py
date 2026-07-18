"""OnyxOdds adapter: parses the recon mainLines capture into the canonical
DFS-prop shape. Numbers asserted against tests/fixtures/recon/onyxodds_sample.json
(the VERIFIED-REAL structure; see its _note for value provenance). The live browser
fetch (fetch_onyxodds_board) is LOCAL-ONLY + unmockable-cheaply, so it is NOT
exercised here beyond an import/signature smoke check."""
import inspect
import json
from pathlib import Path

from edge.data.onyxodds import parse_mainlines, fetch_onyxodds_board, _make_bearer_grabber

FIX = Path(__file__).parents[1] / "fixtures" / "recon"


def _sample():
    return json.loads((FIX / "onyxodds_sample.json").read_text(encoding="utf-8"))


def _by(props):
    return {(p["player"], p["prop_type"]): p for p in props}


def test_parses_two_sided_player_props_with_paired_american_odds():
    props = parse_mainlines(_sample(), "wnba")
    assert props and all(p["platform"] == "onyxodds" for p in props)
    by = _by(props)

    # selection is the clean player name; selectionPoints is the line; the over and
    # under selections at the same (player, points) pair into ONE priced prop.
    stevens = by[("Azurá Stevens", "Points")]
    assert stevens["line"] == 12.5
    assert stevens["odds"]["over"]["american"] == -104
    assert stevens["odds"]["under"]["american"] == -128

    bueckers = by[("Paige Bueckers", "Points")]
    assert bueckers["line"] == 21.5
    assert (bueckers["odds"]["over"]["american"], bueckers["odds"]["under"]["american"]) == (-125, -106)

    # marketName -> canonical cross-book prop types (edge/sources.STAT_ALIASES).
    kuier = by[("Awak Sabit Bior Kuier", "Rebounds")]
    assert kuier["line"] == 4.5
    assert (kuier["odds"]["over"]["american"], kuier["odds"]["under"]["american"]) == (118, -151)

    ogun = by[("Arike Ogunbowale", "Rebounds")]
    assert (ogun["odds"]["over"]["american"], ogun["odds"]["under"]["american"]) == (-106, -122)

    cloud_ast = by[("Natasha Cloud", "Assists")]
    assert cloud_ast["line"] == 4.5
    assert (cloud_ast["odds"]["over"]["american"], cloud_ast["odds"]["under"]["american"]) == (-152, 122)

    # "Player Points + Rebounds + Assists" canonicalizes to the PP-style combo key.
    cloud_pra = by[("Natasha Cloud", "Pts+Rebs+Asts")]
    assert cloud_pra["line"] == 19.5
    assert (cloud_pra["odds"]["over"]["american"], cloud_pra["odds"]["under"]["american"]) == (-115, -105)


def test_non_player_and_alt_lines_are_dropped():
    props = parse_mainlines(_sample(), "wnba")
    # moneyline (not prefixed player_) is skipped entirely — no team "selection"
    # leaks in as a player, and no Moneyline prop type is emitted.
    assert not any(p["player"] == "Dallas Wings" for p in props)
    assert not any(p["prop_type"] == "Moneyline" for p in props)
    # The isMain:false alt line (Paige Bueckers 25.5) is dropped; her only prop is
    # the main 21.5 line.
    bueckers_lines = {p["line"] for p in props if p["player"] == "Paige Bueckers"}
    assert bueckers_lines == {21.5}


def test_one_sided_market_emits_one_sided_odds():
    payload = {"data": {"g": {"markets": {"player_points": {
        "Solo Over 9.5": {"selection": "Solo Scorer", "marketName": "Player Points",
                          "market": "player_points", "selectionPoints": 9.5,
                          "selectionLine": "over", "lastPrice": -110,
                          "isMain": True, "isLocked": False},
    }}}}}
    props = parse_mainlines(payload, "wnba")
    assert len(props) == 1
    p = props[0]
    assert p["player"] == "Solo Scorer" and p["line"] == 9.5
    assert p["odds"]["over"]["american"] == -110
    assert p["odds"]["under"]["american"] is None


def test_locked_selections_are_skipped():
    payload = {"data": {"g": {"markets": {"player_points": {
        # over is locked -> excluded; under survives as a one-sided prop.
        "X Over 5.5": {"selection": "Lock Test", "marketName": "Player Points",
                       "market": "player_points", "selectionPoints": 5.5,
                       "selectionLine": "over", "lastPrice": -120,
                       "isMain": True, "isLocked": True},
        "X Under 5.5": {"selection": "Lock Test", "marketName": "Player Points",
                        "market": "player_points", "selectionPoints": 5.5,
                        "selectionLine": "under", "lastPrice": -110,
                        "isMain": True, "isLocked": False},
    }}}}}
    props = parse_mainlines(payload, "wnba")
    assert len(props) == 1
    assert props[0]["odds"]["over"]["american"] is None
    assert props[0]["odds"]["under"]["american"] == -110


def test_fully_locked_market_emits_nothing():
    payload = {"data": {"g": {"markets": {"player_points": {
        "X Over 5.5": {"selection": "Ghost", "marketName": "Player Points",
                       "market": "player_points", "selectionPoints": 5.5,
                       "selectionLine": "over", "lastPrice": -120,
                       "isMain": True, "isLocked": True},
    }}}}}
    assert parse_mainlines(payload, "wnba") == []


def test_empty_and_missing_payload_are_safe():
    assert parse_mainlines(None) == []
    assert parse_mainlines({}) == []
    assert parse_mainlines({"data": {}}) == []


def test_fetch_onyxodds_board_importable_with_league_key_signature():
    # The live browser fetch is local-only/unverified; we don't drive it, but it
    # must be importable and take the league key as its leading parameter.
    assert callable(fetch_onyxodds_board)
    params = list(inspect.signature(fetch_onyxodds_board).parameters)
    assert params[0] == "league_key"


class _FakeReq:
    def __init__(self, url, headers):
        self.url = url
        self.headers = headers


def test_bearer_capture_is_gated_to_onyx_api_host():
    # The grabber must ignore a bearer on a third-party/analytics request (which may
    # carry a DIFFERENT token) and only capture the one sent to api.onyxodds.com.
    holder = {"bearer": None}
    grab = _make_bearer_grabber(holder)

    grab(_FakeReq("https://analytics.example.com/collect",
                  {"authorization": "Bearer WRONG-third-party-token"}))
    assert holder["bearer"] is None                          # off-host bearer ignored

    grab(_FakeReq("https://api.onyxodds.com/api/user/me",
                  {"authorization": "Bearer ONYX-real-token"}))
    assert holder["bearer"] == "Bearer ONYX-real-token"      # on-host bearer captured

    # First on-host bearer wins; later ones don't overwrite it.
    grab(_FakeReq("https://api.onyxodds.com/api/odds/mainLines/WNBA",
                  {"authorization": "Bearer ONYX-later-token"}))
    assert holder["bearer"] == "Bearer ONYX-real-token"


def test_profile_dir_env_override_and_default(monkeypatch):
    from pathlib import Path
    from edge.data.onyxodds import profile_dir

    monkeypatch.setenv("EDGE_ONYX_PROFILE", r"C:\somewhere\onyx")
    assert profile_dir() == Path(r"C:\somewhere\onyx")

    monkeypatch.delenv("EDGE_ONYX_PROFILE")
    # default: one login shared by every clone/worktree, under the user's home
    assert profile_dir() == Path.home() / ".the-edge" / "onyx-profile"
