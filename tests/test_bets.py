"""edge/bets.open_bets_table now returns a Supabase-backed BetsStore (Airtable retired,
spec 2026-07-14-the-edge-pickstore-supabase-migration-design.md). The store's own
behavior (get_pending / parse_legs / settle) is covered in test_pick_store.py; here we
assert the factory contract: it builds a BetsStore and refuses to run without creds."""
import pytest

from edge.bets import open_bets_table
from edge.pick_store import BetsStore


def test_open_bets_table_requires_supabase_creds(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    with pytest.raises(RuntimeError) as e:
        open_bets_table()
    assert "configure Supabase" in str(e.value)


def test_open_bets_table_builds_a_bets_store(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "svc-key")
    store = open_bets_table()
    assert isinstance(store, BetsStore)
    for method in ("get_pending", "parse_legs", "settle"):
        assert callable(getattr(store, method))
