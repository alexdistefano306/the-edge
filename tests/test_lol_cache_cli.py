"""LoL cache Blob restore (edge.lol_cache_cli restore) — the cloud half of the
bridge. FAIL-SOFT is the whole point: no token / no blobs / any exception must be a
clean no-op that returns 0 and NEVER raises, so a missing LoL cache leaves the scan
exactly as today (LoL projectable=0). No live network — list_snapshot_paths and
requests.get are monkeypatched.
"""
import json

import edge.lol_cache_cli as cli
from edge.data import lol as lol_data


class _FakeResp:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


def _use_tmp_cache(tmp_path, monkeypatch):
    """Redirect edge.data.lol.CACHE_DIR (which the CLI reads at call time) into a
    tmp dir so a restore never touches the real repo cache."""
    monkeypatch.setattr(lol_data, "CACHE_DIR", str(tmp_path / "cache" / "lol"))


# ---- happy path -------------------------------------------------------------


def test_restore_writes_cache_file_and_returns_zero(tmp_path, monkeypatch):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    payload = json.dumps([{"player": "Mid Star", "kills": 6}]).encode("utf-8")
    monkeypatch.setattr(cli, "list_snapshot_paths",
                        lambda token, prefix: {"lol/matches_cargo.json": "https://blob/x"})
    monkeypatch.setattr(cli.requests, "get", lambda url, timeout=60: _FakeResp(payload))

    rc = cli.restore()

    assert rc == 0
    dest = tmp_path / "cache" / "lol" / "matches_cargo.json"
    assert dest.exists()
    assert dest.read_bytes() == payload


def test_restore_round_trips_into_load_cached_matches(tmp_path, monkeypatch):
    """End-to-end path mapping proof: a blob at lol/matches_cargo.json lands where
    edge.data.lol.load_cached_matches('cargo') reads it back — the exact basename
    contract the whole bridge depends on."""
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    rows = [{"player": "Support Ace", "assists": 12, "game_id": "G1"}]
    monkeypatch.setattr(cli, "list_snapshot_paths",
                        lambda token, prefix: {"lol/matches_cargo.json": "https://blob/x"})
    monkeypatch.setattr(cli.requests, "get",
                        lambda url, timeout=60: _FakeResp(json.dumps(rows).encode("utf-8")))

    assert cli.restore() == 0
    assert lol_data.load_cached_matches("cargo") == rows


def test_restore_writes_every_source_blob(tmp_path, monkeypatch):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    monkeypatch.setattr(cli, "list_snapshot_paths", lambda token, prefix: {
        "lol/matches_cargo.json": "https://blob/cargo",
        "lol/matches_oe.json": "https://blob/oe",
    })
    monkeypatch.setattr(cli.requests, "get",
                        lambda url, timeout=60: _FakeResp(b"[]"))

    assert cli.restore() == 0
    base = tmp_path / "cache" / "lol"
    assert (base / "matches_cargo.json").exists()
    assert (base / "matches_oe.json").exists()


# ---- fail-soft modes (each must return 0 and never raise) -------------------


def test_restore_no_token_is_clean_noop(tmp_path, monkeypatch, capsys):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    # If it ever reached the network it'd blow up — prove it doesn't.
    def _boom(*a, **k):
        raise AssertionError("must not list blobs without a token")
    monkeypatch.setattr(cli, "list_snapshot_paths", _boom)

    rc = cli.restore()

    assert rc == 0
    out = capsys.readouterr().out
    assert "BLOB_READ_WRITE_TOKEN" in out
    assert not (tmp_path / "cache" / "lol").exists()   # nothing created


def test_restore_no_blobs_is_clean_noop(tmp_path, monkeypatch, capsys):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    monkeypatch.setattr(cli, "list_snapshot_paths", lambda token, prefix: {})

    rc = cli.restore()

    assert rc == 0
    assert "no blobs under lol/" in capsys.readouterr().out


def test_restore_listing_raises_is_swallowed(tmp_path, monkeypatch, capsys):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    def _boom(token, prefix):
        raise RuntimeError("blob API 500")
    monkeypatch.setattr(cli, "list_snapshot_paths", _boom)

    rc = cli.restore()   # must NOT raise

    assert rc == 0
    assert "no LoL cache to restore" in capsys.readouterr().out


def test_restore_download_raises_is_swallowed(tmp_path, monkeypatch, capsys):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    monkeypatch.setattr(cli, "list_snapshot_paths",
                        lambda token, prefix: {"lol/matches_cargo.json": "https://blob/x"})
    def _boom(url, timeout=60):
        raise ConnectionError("net down")
    monkeypatch.setattr(cli.requests, "get", _boom)

    rc = cli.restore()   # must NOT raise mid-download

    assert rc == 0
    assert "no LoL cache to restore" in capsys.readouterr().out


def test_restore_skips_folder_marker_pathname(tmp_path, monkeypatch):
    """A pathname with no basename (a trailing-slash folder marker) is skipped, not
    written as an empty file."""
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "tok")
    monkeypatch.setattr(cli, "list_snapshot_paths",
                        lambda token, prefix: {"lol/": "https://blob/folder"})
    def _boom(*a, **k):
        raise AssertionError("must not download a folder marker")
    monkeypatch.setattr(cli.requests, "get", _boom)

    assert cli.restore() == 0


# ---- CLI wiring -------------------------------------------------------------


def test_main_restore_subcommand_returns_zero(tmp_path, monkeypatch):
    _use_tmp_cache(tmp_path, monkeypatch)
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    assert cli.main(["restore"]) == 0
