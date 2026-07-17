"""Picks-table factory. Airtable is retired (its free-plan API cap broke the pick log,
spec docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md):
``open_table()`` now returns a Supabase-backed ``PicksStore`` (edge/pick_store) exposing
the same client methods (log_pick / get_ungraded / set_grade / ...) the pure-logic
consumers call, so grade_run/clv/scorecard are unchanged. Config: SUPABASE_URL /
SUPABASE_KEY (see migrations/0001_pickstore.sql)."""
from edge.pick_store import open_picks_store


def open_table():
    """Live Supabase-backed PicksStore from SUPABASE_URL / SUPABASE_KEY."""
    return open_picks_store()
