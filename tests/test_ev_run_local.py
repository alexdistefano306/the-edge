"""ev_run_local is the LOCAL ev-refresh entrypoint. It LOOPS active_leagues(),
building per-league consensus (Pinnacle + FanDuel + DK) x DFS (PrizePicks +
Underdog), and folds DK's browser fetch (fetch_dk_props_browser_multi) into the
DK source health. NO real browser or network is launched here — every fetch is
monkeypatched to return canned rows, PP_PACING_S is zeroed, and active_leagues is
pinned to a fixed set so the tests don't depend on today's date/season windows."""
import json

import pytest

import edge.ev_run_local as ev_run_local
from edge.data import onyxodds as _onyxodds
from edge.data import parlayplay as _parlayplay
from edge.data import prophetx as _prophetx
from edge.data import rebet as _rebet
from edge.leagues import LEAGUES
from edge.sources import normalize_prop

# Canned book rows / DFS props keyed so per-league fakes can hand back the right
# league's data (Pinnacle by pinnacle_league id, PP by pp_league_id, DK by key).
_DK_ROWS = {
    "mlb": [{"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
             "line": 6.5, "over_american": -130, "under_american": 100}],
    "wnba": [{"book": "dk", "player": "A'ja Wilson", "prop_type": "Points",
              "line": 22.5, "over_american": -118, "under_american": -102}],
}
_PIN_ROWS = {
    LEAGUES["mlb"]["pinnacle_league"]: [
        {"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts",
         "line": 6.5, "over_american": -120, "under_american": -105}],
    LEAGUES["wnba"]["pinnacle_league"]: [
        {"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
         "line": 22.5, "over_american": -115, "under_american": -105}],
}
_PP_PROPS = {
    LEAGUES["mlb"]["pp_league_id"]: [normalize_prop("Kevin Gausman", "Strikeouts", 6.5, "PrizePicks")],
    LEAGUES["wnba"]["pp_league_id"]: [normalize_prop("A'ja Wilson", "Points", 22.5, "PrizePicks")],
}


def _dk_multi_ok(cfgs):
    rows_by, health = {}, {}
    for c in cfgs:
        rows = _DK_ROWS.get(c["key"], [])
        rows_by[c["key"]] = rows
        health[c["key"]] = {"ok": True, "props": len(rows)}
    return rows_by, health


def _pinnacle_ok(league):
    return _PIN_ROWS.get(league, [])


def _fanduel_empty(**kw):
    return []


def _pp_ok(league_id, mlb_team_names=True):
    return _PP_PROPS.get(league_id, [])


def _ud_payload_ok():
    return {"sentinel": True}


def _parse_ud_empty(payload, sport_id, mlb_team_names=True):
    return []


def _patch(monkeypatch, *, leagues, dk=_dk_multi_ok, pinnacle=_pinnacle_ok,
           fanduel=_fanduel_empty, pp=_pp_ok, ud_parse=_parse_ud_empty,
           ud_payload=_ud_payload_ok):
    monkeypatch.setattr(ev_run_local, "PP_PACING_S", 0)
    monkeypatch.setattr(ev_run_local, "active_leagues",
                        lambda today=None: [(k, LEAGUES[k]) for k in leagues])
    monkeypatch.setattr(ev_run_local, "fetch_dk_props_browser_multi", dk)
    monkeypatch.setattr(ev_run_local, "fetch_pinnacle_props", pinnacle)
    monkeypatch.setattr(ev_run_local, "fetch_fd_props", fanduel)
    monkeypatch.setattr(ev_run_local, "fetch_pp", pp)
    monkeypatch.setattr(ev_run_local, "fetch_ud_payload", ud_payload)
    monkeypatch.setattr(ev_run_local, "parse_ud", ud_parse)
    # main() now wires LOCAL_APP_FETCHERS = CLOUD_APP_FETCHERS + onyxodds (Plan-2
    # Task 5). Stub every registry app's board fetch so main()-driven tests stay
    # hermetic: no live parlayplay.io / prophetx.co / Rebet CloudFront CDN GET,
    # and — critically — no Camoufox launch for OnyxOdds' local browser fetch.
    monkeypatch.setattr(_parlayplay, "fetch_offering", lambda: {"offerings": []})
    monkeypatch.setattr(_prophetx, "fetch_prophetx_board", lambda key: [])
    monkeypatch.setattr(_rebet, "fetch_rebet_props", lambda sport_id, league_id, **k: [])
    monkeypatch.setattr(_onyxodds, "fetch_onyxodds_board", lambda key: {})


def _run(tmp_path, monkeypatch, **kw):
    monkeypatch.chdir(tmp_path)
    _patch(monkeypatch, **kw)
    ev_run_local.main()
    return json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))


def _by_player(board, name):
    return [r for r in board["props"] if r["player"] == name]


def test_rows_are_league_tagged_and_dk_health_folds_per_league(tmp_path, monkeypatch):
    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"))

    # Every emitted row carries its league (ev.py is league-unaware; the runner tags).
    assert {r["league"] for r in board["props"]} == {"mlb", "wnba"}
    gaus = _by_player(board, "Kevin Gausman")[0]
    wilson = _by_player(board, "A'ja Wilson")[0]
    assert gaus["league"] == "mlb" and wilson["league"] == "wnba"
    # DK + Pinnacle both priced each player -> line_match edge rows, proving both
    # leagues' book rows actually entered the per-league devig consensus.
    assert gaus["line_match"] and sorted(gaus["books"]) == ["dk", "pinnacle"]
    assert wilson["line_match"] and sorted(wilson["books"]) == ["dk", "pinnacle"]

    # fetch_dk_props_browser_multi's per-league health folds into sources["dk"].
    dk = board["sources"]["dk"]
    assert dk["ok"] is True and dk["props"] == 2
    assert dk["leagues"] == {"mlb": {"ok": True, "props": 1},
                             "wnba": {"ok": True, "props": 1}}
    assert board["schema_version"] == 2


def test_dk_session_death_is_fail_soft_across_all_leagues(tmp_path, monkeypatch):
    def _dead_dk(cfgs):
        raise RuntimeError("camoufox launch failed")

    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"), dk=_dead_dk)

    dk = board["sources"]["dk"]
    assert dk["ok"] is False
    for key in ("mlb", "wnba"):
        assert dk["leagues"][key]["ok"] is False
        assert "camoufox launch failed" in dk["leagues"][key]["error"]
    # The run still completes and publishes: Pinnacle alone still devigs + joins per
    # league, so a dead DK degrades both leagues, it doesn't crash the run.
    gaus = _by_player(board, "Kevin Gausman")[0]
    wilson = _by_player(board, "A'ja Wilson")[0]
    assert gaus["line_match"] and gaus["books"] == ["pinnacle"]
    assert wilson["line_match"] and wilson["books"] == ["pinnacle"]


def test_wnba_join_failure_exits_naming_wnba_while_mlb_publishes(tmp_path, monkeypatch):
    # WNBA books price A'ja Wilson but WNBA DFS prices a different (drifted) name:
    # both sides have data, nothing joins -> a league-scoped match failure.
    def _pp_wnba_drift(league_id, mlb_team_names=True):
        if league_id == LEAGUES["wnba"]["pp_league_id"]:
            return [normalize_prop("Ghost Player", "Points", 99.5, "PrizePicks")]
        return _PP_PROPS.get(league_id, [])

    monkeypatch.chdir(tmp_path)
    _patch(monkeypatch, leagues=("mlb", "wnba"), pp=_pp_wnba_drift)
    with pytest.raises(SystemExit) as exc:
        ev_run_local.main()
    assert "wnba" in str(exc.value)
    assert "mlb" not in str(exc.value)   # MLB joined fine, must not be blamed

    # The board is written BEFORE the exit, so MLB's healthy rows still publish.
    board = json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))
    assert _by_player(board, "Kevin Gausman")[0]["league"] == "mlb"
    assert not any(r["league"] == "wnba" for r in board["props"])


def test_source_dead_for_one_league_is_isolated_from_the_other(tmp_path, monkeypatch):
    # Pinnacle 503s for WNBA only; MLB Pinnacle is fine.
    def _pin_wnba_dead(league):
        if league == LEAGUES["wnba"]["pinnacle_league"]:
            raise RuntimeError("pinnacle wnba 503")
        return _PIN_ROWS.get(league, [])

    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"), pinnacle=_pin_wnba_dead)

    pin = board["sources"]["pinnacle"]
    assert pin["ok"] is False
    assert pin["leagues"]["mlb"] == {"ok": True, "props": 1}
    assert pin["leagues"]["wnba"]["ok"] is False
    assert "503" in pin["leagues"]["wnba"]["error"]
    # Every OTHER source stays healthy — one league's dead source is isolated.
    for name in ("dk", "fanduel", "prizepicks", "underdog"):
        assert board["sources"][name]["ok"] is True
    # WNBA still joins on DK alone (Pinnacle dropped); MLB keeps both books.
    assert _by_player(board, "A'ja Wilson")[0]["books"] == ["dk"]
    assert sorted(_by_player(board, "Kevin Gausman")[0]["books"]) == ["dk", "pinnacle"]


def test_source_unconfigured_for_a_league_is_skipped_not_errored(tmp_path, monkeypatch):
    # Tennis has no pinnacle_league -> Pinnacle must be absent from its leagues map
    # (skipped silently), never a dead entry, and Pinnacle stays ok on MLB.
    board = _run(tmp_path, monkeypatch, leagues=("mlb", "tennis"))

    pin = board["sources"]["pinnacle"]
    assert set(pin["leagues"]) == {"mlb"} and pin["ok"] is True
    # DK still attempts tennis (discovery cfg) and reports it healthy-but-empty.
    assert board["sources"]["dk"]["leagues"]["tennis"] == {"ok": True, "props": 0}


def test_underdog_shared_payload_death_marks_every_ud_league_dead(tmp_path, monkeypatch):
    def _ud_payload_dead():
        raise RuntimeError("underdog 9MB GET timed out")

    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"), ud_payload=_ud_payload_dead)

    ud = board["sources"]["underdog"]
    assert ud["ok"] is False
    for key in ("mlb", "wnba"):
        assert ud["leagues"][key]["ok"] is False
        assert "timed out" in ud["leagues"][key]["error"]
    # A dead shared UD payload doesn't stop the run — books + PP still join per league.
    assert _by_player(board, "Kevin Gausman")[0]["line_match"]
