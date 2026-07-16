"""edge/airtable.open_table now returns a Supabase-backed PicksStore (Airtable retired,
spec 2026-07-14-the-edge-pickstore-supabase-migration-design.md). The store's own
behavior is covered in test_pick_store.py; here we assert the factory contract: it
builds a PicksStore, and refuses to run without Supabase creds (no silent fallback)."""
import pytest

from edge.airtable import open_table
from edge.pick_store import PicksStore


def test_open_table_requires_supabase_creds(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    with pytest.raises(RuntimeError) as e:
        open_table()
    assert "configure Supabase" in str(e.value)


def test_open_table_builds_a_picks_store(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "svc-key")
    store = open_table()
    assert isinstance(store, PicksStore)
    # The client surface the pure-logic consumers rely on is present.
    for method in ("log_pick", "get_ungraded", "set_grade", "get_unscored",
                   "write", "won_lost_picks"):
        assert callable(getattr(store, method))
