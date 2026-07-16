"""Bets-ledger factory (Build 2b auto-settle). Airtable is retired (spec
docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md):
``open_bets_table()`` now returns a Supabase-backed ``BetsStore`` (edge/pick_store) with
the same methods (get_pending / parse_legs / settle), so settle_run is unchanged.
Config: SUPABASE_URL / SUPABASE_KEY (see migrations/0001_pickstore.sql)."""
from edge.pick_store import open_bets_store


def open_bets_table():
    """Live Supabase-backed BetsStore from SUPABASE_URL / SUPABASE_KEY."""
    return open_bets_store()
