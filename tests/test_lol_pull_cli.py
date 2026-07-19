"""LoL local pull CLI (edge.lol_pull_cli) — smoke / arg-parse only.

The pull itself is LIVE and RESIDENTIAL-ONLY (Leaguepedia Cargo / Oracle's Elixir),
so there is NO live test — edge.data.lol.matches is monkeypatched to a canned
return, exactly as every other fetcher here is. We assert the CLI parses its args,
resolves a default `since`, calls matches() with the right source, and exits 0.
"""
import edge.lol_pull_cli as cli
from edge.data import lol as lol_data


def test_pull_defaults_to_cargo_and_season_since(monkeypatch, capsys):
    seen = {}
    def _fake_matches(since, source="cargo"):
        seen["since"] = since
        seen["source"] = source
        return [{"player": "Mid Star"}]
    monkeypatch.setattr(lol_data, "matches", _fake_matches)

    rc = cli.main([])

    assert rc == 0
    assert seen["source"] == "cargo"
    # default since is edge.scan._lol_since() -> an ISO 'YYYY-MM-DD' string
    assert isinstance(seen["since"], str) and len(seen["since"]) == 10
    assert "1 matches cached" in capsys.readouterr().out


def test_pull_honours_explicit_source_and_since(monkeypatch, capsys):
    seen = {}
    def _fake_matches(since, source="cargo"):
        seen["since"] = since
        seen["source"] = source
        return [{"player": "A"}, {"player": "B"}]
    monkeypatch.setattr(lol_data, "matches", _fake_matches)

    rc = cli.main(["--source", "oe", "--since", "2026-01-01"])

    assert rc == 0
    assert seen == {"source": "oe", "since": "2026-01-01"}
    assert "2 matches cached" in capsys.readouterr().out


def test_pull_empty_result_warns_and_still_exits_zero(monkeypatch, capsys):
    """matches() is fail-soft — a live failure with no prior cache yields []. The
    CLI must warn (nothing to publish) but still exit 0, never crash the user's
    terminal."""
    monkeypatch.setattr(lol_data, "matches", lambda since, source="cargo": [])

    rc = cli.main(["--since", "2026-01-01"])

    assert rc == 0
    out = capsys.readouterr().out
    assert "0 matches cached" in out
    assert "WARNING" in out


def test_pull_rejects_unknown_source(monkeypatch):
    import pytest
    monkeypatch.setattr(lol_data, "matches", lambda since, source="cargo": [])
    with pytest.raises(SystemExit):   # argparse choices gate
        cli.main(["--source", "bogus"])
