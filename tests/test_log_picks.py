"""Tests for scripts/log_picks.py — the no-MCP Claude Code write path. No live network:
validation is pure, and the insert path is driven through a monkeypatched SupabaseRest so
the all-or-nothing intake and column guards are exercised without credentials."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), os.pardir, "scripts"))
import log_picks  # noqa: E402


def _good_pick(**over):
    p = {
        "player": "Shohei Ohtani", "sport": "MLB", "prop_type": "Total Bases",
        "line": 1.5, "direction": "Over", "bet_status": "BET",
        "edge_type": "Statistical", "key_factors": ["platoon", "park"],
        "reasoning": "RHP with reverse splits; hitter's park; recent form strong.",
        "blind_projection": 1.9, "reveal_delta": 0.4, "model_agreement": "agrees",
        "data_gaps_hit": "",
    }
    p.update(over)
    return p


def test_prepare_applies_defaults():
    [p] = log_picks.prepare([_good_pick()])
    assert p["result"] == "Pending"
    assert p["model_version"] == "v3.8"


def test_validate_rejects_missing_required_field():
    bad = _good_pick()
    del bad["reasoning"]
    with pytest.raises(ValueError, match="missing required field: reasoning"):
        log_picks.validate(bad, 0)


def test_validate_rejects_unknown_column():
    with pytest.raises(ValueError, match="unknown column"):
        log_picks.validate(_good_pick(confidence="high"), 0)


def test_validate_rejects_cron_owned_column():
    with pytest.raises(ValueError, match="cron-owned"):
        log_picks.validate(_good_pick(clv=0.3), 0)


def test_validate_key_factors_must_be_array():
    with pytest.raises(ValueError, match="key_factors must be a JSON array"):
        log_picks.validate(_good_pick(key_factors="platoon,park"), 0)


def test_empty_data_gaps_hit_is_allowed():
    log_picks.validate(_good_pick(data_gaps_hit=""), 0)  # no raise


def test_dry_run_writes_nothing(tmp_path, capsys, monkeypatch):
    f = tmp_path / "picks.json"
    f.write_text(json.dumps([_good_pick()]), encoding="utf-8")

    def _boom():
        raise AssertionError("from_env must not be called on a dry run")

    monkeypatch.setattr(log_picks.SupabaseRest, "from_env", staticmethod(_boom))
    assert log_picks.main([str(f), "--dry-run"]) == 0
    assert "dry-run" in capsys.readouterr().out


def test_batch_aborts_before_any_write_when_one_pick_is_bad(tmp_path, monkeypatch):
    bad = _good_pick(player="No Reasoning")
    del bad["reasoning"]
    f = tmp_path / "picks.json"
    f.write_text(json.dumps([_good_pick(), bad]), encoding="utf-8")

    class _Rest:
        inserts = []

        def insert(self, table, row):
            _Rest.inserts.append(row)
            return {"id": "x", **row}

    monkeypatch.setattr(log_picks.SupabaseRest, "from_env", staticmethod(lambda: _Rest()))
    with pytest.raises(ValueError, match="No Reasoning"):
        log_picks.main([str(f)])
    assert _Rest.inserts == []   # nothing written — validation runs before any insert


def test_main_inserts_each_valid_pick(tmp_path, monkeypatch):
    f = tmp_path / "picks.json"
    f.write_text(json.dumps([_good_pick(), _good_pick(player="Aaron Judge")]),
                 encoding="utf-8")
    sent = []

    class _Rest:
        def insert(self, table, row):
            sent.append((table, row))
            return {"id": f"id-{len(sent)}", **row}

    monkeypatch.setattr(log_picks.SupabaseRest, "from_env", staticmethod(lambda: _Rest()))
    assert log_picks.main([str(f)]) == 0
    assert [t for t, _ in sent] == ["picks", "picks"]
    assert sent[0][1]["result"] == "Pending" and sent[0][1]["model_version"] == "v3.8"
