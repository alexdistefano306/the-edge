"""Calibration CLI: archives + box scores in, report out. All fetchers are
module attributes monkeypatched here — no network in tests."""
import json

import edge.calib_run_cli as cli


def test_run_writes_report_and_json(tmp_path, monkeypatch):
    board = {"schema_version": 2, "props": [
        {"player": f"P{i}", "prop_type": "Points", "line": 16.5, "consensus_p": 0.5,
         "line_match": True, "league": "wnba", "books": ["fanduel"], "side": "over"}
        for i in range(60)]}
    monkeypatch.setattr(cli, "list_archive_paths",
                        lambda days: ["ev/archive/2026-07-11T23-00-00-000Z.json"])
    monkeypatch.setattr(cli, "fetch_board", lambda path: board)
    monkeypatch.setattr(cli, "stats_for",
                        lambda league, date: {f"p{i}": {"points": 17, "rebounds": 5,
                                                        "assists": 3, "threes": 1}
                                              for i in range(60)})
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)
    cli.main(["--days", "7"])
    md = list(tmp_path.glob("dispersion-*.md"))
    js = list(tmp_path.glob("dispersion-*.json"))
    assert len(md) == 1 and len(js) == 1
    data = json.loads(js[0].read_text(encoding="utf-8"))
    assert "Points" in data["fits"]["wnba"]   # fits nested by league


def test_run_survives_a_dead_stats_source(tmp_path, monkeypatch, capsys):
    """The board yields a real observation, so the per-(league, date) stats loop
    actually RUNS and the raising stats_for fires inside it — deleting the CLI's
    try/except around stats_for must fail this test. The run still finishes:
    reason printed, 0 graded, report written."""
    board = {"schema_version": 2, "props": [
        {"player": "A'ja Wilson", "prop_type": "Points", "line": 22.5,
         "consensus_p": 0.5, "line_match": True, "league": "wnba",
         "books": ["fanduel"], "side": "over"}]}
    monkeypatch.setattr(cli, "list_archive_paths",
                        lambda days: ["ev/archive/2026-07-11T23-00-00-000Z.json"])
    monkeypatch.setattr(cli, "fetch_board", lambda path: board)
    def boom(league, date):
        raise RuntimeError("wnba cdn down")
    monkeypatch.setattr(cli, "stats_for", boom)
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)
    cli.main(["--days", "7"])   # must not raise
    out = capsys.readouterr().out
    assert "FAILED" in out and "wnba" in out   # the printed per-date reason
    assert "0 graded" in out                   # the dead source contributed nothing
    assert len(list(tmp_path.glob("dispersion-*.md"))) == 1   # exit path completed


def test_non_converged_fit_is_dropped(tmp_path, monkeypatch, capsys):
    """A fit whose estimator hit the iteration cap (iterations == 20, the
    unraised non-convergence tell) must never reach the report — dropped, named
    in stdout, and excluded from both the fits table and the merged 'new'
    dispersion used for validation."""
    monkeypatch.setattr(cli, "list_archive_paths",
                        lambda days: ["ev/archive/2026-07-11T23-00-00-000Z.json"])
    monkeypatch.setattr(cli, "fetch_board", lambda path: {"props": []})
    monkeypatch.setattr(cli, "stats_for", lambda league, date: {})
    monkeypatch.setattr(cli, "fit_all", lambda graded: {
        ("wnba", "Points"): {"c": 1.40, "n": 200, "iterations": 6, "ci90": (1.30, 1.50)},
        ("wnba", "Rebounds"): {"c": 9.90, "n": 120, "iterations": 20, "ci90": (1.0, 20.0),
                               "provisional": True},
    })
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)
    cli.main(["--days", "7"])
    out = capsys.readouterr().out
    data = json.loads(list(tmp_path.glob("dispersion-*.json"))[0].read_text(encoding="utf-8"))
    assert "Points" in data["fits"]["wnba"] and "Rebounds" not in data["fits"]["wnba"]
    assert "Rebounds" in out           # the dropped prop is named
    assert "1 fits" in out             # summary counts survivors only
