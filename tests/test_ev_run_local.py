"""ev_run_local is the LOCAL ev-refresh entrypoint that folds DK's browser fetch
(edge.data.dk_browser.fetch_dk_props_browser) into consensus alongside Pinnacle/
FanDuel. NO real browser is launched here — fetch_dk_props_browser is always
monkeypatched to return canned rows."""
import json

import edge.ev_run_local as ev_run_local
from edge.sources import normalize_prop


def _fake_dk():
    return [{"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
              "line": 6.5, "over_american": -130, "under_american": 100}]


def _fake_pinnacle():
    return [{"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts",
              "line": 6.5, "over_american": -120, "under_american": -105}]


def _fake_fanduel():
    return []


def _fake_pp():
    return [normalize_prop("Kevin Gausman", "Strikeouts", 6.5, "PrizePicks")]


def _fake_ud():
    return []


def _patch_all(monkeypatch, dk=_fake_dk):
    monkeypatch.setattr(ev_run_local, "fetch_dk_props_browser", dk)
    monkeypatch.setattr(ev_run_local, "fetch_pinnacle_props", _fake_pinnacle)
    monkeypatch.setattr(ev_run_local, "fetch_fd_props", _fake_fanduel)
    monkeypatch.setattr(ev_run_local, "fetch_pp", _fake_pp)
    monkeypatch.setattr(ev_run_local, "fetch_ud", _fake_ud)


def test_main_folds_dk_browser_rows_into_consensus(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _patch_all(monkeypatch)

    ev_run_local.main()

    board = json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))
    assert board["sources"]["dk"]["ok"] is True
    assert board["sources"]["dk"]["props"] == 1
    # DK + Pinnacle both priced Kevin Gausman Strikeouts 6.5 -> line_match edge row,
    # proving DK's browser rows actually entered the devig consensus (not just health).
    edged = [r for r in board["props"] if r["line_match"]]
    assert edged and edged[0]["player"] == "Kevin Gausman"
    assert sorted(edged[0]["books"]) == ["dk", "pinnacle"]


def test_main_stays_fail_soft_when_dk_browser_dies(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def _dead_dk():
        raise RuntimeError("camoufox launch failed")

    _patch_all(monkeypatch, dk=_dead_dk)

    ev_run_local.main()

    board = json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))
    assert board["sources"]["dk"]["ok"] is False
    assert "camoufox launch failed" in board["sources"]["dk"]["error"]
    # The run still completes and publishes: Pinnacle alone (no DK) still devigs and
    # line-matches on its own -- the dead DK source degrades, it doesn't crash the run.
    edged = [r for r in board["props"] if r["line_match"]]
    assert edged and sorted(edged[0]["books"]) == ["pinnacle"]
