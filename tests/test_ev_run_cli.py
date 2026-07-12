"""ev_run_cli is the CI ev-refresh entrypoint and the home of the shared
multi-league core (build_board). It LOOPS active_leagues() like the local runner,
but DK is MLB-only plain HTTP (edge/data/dk.fetch_dk_props) — Akamai blocks it for
every league in CI, so the other leagues simply run without DK. NO network here:
every fetch is monkeypatched, PP_PACING_S is zeroed, active_leagues is pinned."""
import json

import edge.ev_run_cli as ev_run_cli
from edge.leagues import LEAGUES
from edge.sources import normalize_prop

_DK_MLB = [{"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
            "line": 6.5, "over_american": -130, "under_american": 100}]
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


def _dk_mlb_ok():
    return list(_DK_MLB)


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


def _patch(monkeypatch, *, leagues, dk=_dk_mlb_ok):
    monkeypatch.setattr(ev_run_cli, "PP_PACING_S", 0)
    monkeypatch.setattr(ev_run_cli, "active_leagues",
                        lambda today=None: [(k, LEAGUES[k]) for k in leagues])
    monkeypatch.setattr(ev_run_cli, "fetch_dk_props", dk)
    monkeypatch.setattr(ev_run_cli, "fetch_pinnacle_props", _pinnacle_ok)
    monkeypatch.setattr(ev_run_cli, "fetch_fd_props", _fanduel_empty)
    monkeypatch.setattr(ev_run_cli, "fetch_pp", _pp_ok)
    monkeypatch.setattr(ev_run_cli, "fetch_ud_payload", _ud_payload_ok)
    monkeypatch.setattr(ev_run_cli, "parse_ud", _parse_ud_empty)


def _run(tmp_path, monkeypatch, **kw):
    monkeypatch.chdir(tmp_path)
    _patch(monkeypatch, **kw)
    ev_run_cli.main()
    return json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))


def test_dk_is_mlb_only_other_leagues_run_without_it(tmp_path, monkeypatch):
    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"))

    # DK is attempted for MLB only in CI — WNBA is absent from DK's leagues map
    # (skipped, not dead) yet still joins on Pinnacle alone.
    dk = board["sources"]["dk"]
    assert set(dk["leagues"]) == {"mlb"} and dk["ok"] is True and dk["props"] == 1
    gaus = [r for r in board["props"] if r["player"] == "Kevin Gausman"][0]
    wilson = [r for r in board["props"] if r["player"] == "A'ja Wilson"][0]
    assert gaus["league"] == "mlb" and sorted(gaus["books"]) == ["dk", "pinnacle"]
    assert wilson["league"] == "wnba" and wilson["books"] == ["pinnacle"]


def test_dk_dead_in_ci_is_fail_soft(tmp_path, monkeypatch):
    def _dead_dk():
        raise RuntimeError("Akamai 403")

    board = _run(tmp_path, monkeypatch, leagues=("mlb",), dk=_dead_dk)

    dk = board["sources"]["dk"]
    assert dk["ok"] is False and dk["leagues"]["mlb"]["ok"] is False
    assert "Akamai 403" in dk["leagues"]["mlb"]["error"]
    # MLB still publishes on Pinnacle alone.
    assert [r for r in board["props"] if r["player"] == "Kevin Gausman"][0]["books"] == ["pinnacle"]


def test_build_board_tiers_are_noop_with_single_priced_app(monkeypatch):
    """UD is today's only per-pick-priced platform: soft consensus can never
    reach SOFT_MIN_BOOKS after self-exclusion, so the board must be identical
    to the pre-tier engine's output for the same inputs."""
    from edge import ev_run_cli as cli
    leagues = [("mlb", {"pinnacle_league": 1, "pp_league_id": "2", "ud_sport_id": "MLB",
                        "mlb_team_names": True,
                        "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                               "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
                  "over_american": -120, "under_american": 100}]
    ud_props = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
                 "team": None, "opponent": None,
                 "odds": {"over": {"american": -110, "multiplier": 1.0},
                          "under": {"american": -130, "multiplier": 0.9}}}]
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: [], ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: ud_props,
        pacing_s=0, now_fn=lambda: "T")
    assert failing == []
    assert len(env["props"]) == 1
    assert "anchor_tier" not in env["props"][0]
