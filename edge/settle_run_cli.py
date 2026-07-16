"""CLI: auto-settle pending Bets slips from box scores.

Run:  python -m edge.settle_run_cli

Requires AIRTABLE_API_KEY (and optionally AIRTABLE_BASE_ID / AIRTABLE_BETS_TABLE_ID)
plus live access to statsapi.mlb.com. Behind a TLS-intercepting proxy, set
REQUESTS_CA_BUNDLE to your proxy's root CA bundle first (see README). Build 2b settles
clean Win/Loss automatically; Flex partials are left Pending for manual settlement until
the per-platform Flex partial-payout rows are verified.
"""
from edge.bets import open_bets_table, BetsClient
from edge.settle_run import settle_pending
from edge.sources import canonical_stat
from edge.grade_run_cli import (
    extract_value,
    gradeable_prop_types,
    fetch_inning_runs_allowed,
    INNING_RUNS_ALLOWED,
)
from edge.data.mlb import fetch_player_id, fetch_schedule, find_game_pk, fetch_boxscore


def fetch_value(player, team, prop_type, game_date):
    """A leg -> the player's real stat for that game, or None. Mirrors
    grade_run_cli.fetch_actual: name+team -> player_id; team+date -> game_pk;
    box score -> value. Returns None on any miss so the slip retries next run.

    The leg's prop type is run through sources.canonical_stat first (matching
    grade_run_cli.fetch_actual) so a leg logged under a board/shorthand label
    (e.g. "H+R+RBI") settles via its canonical mapping; and 1st Inning Runs
    Allowed dispatches to the shared GUMBO live-feed path (Final-gated +
    boxscore-reconciled in grade_run_cli.fetch_inning_runs_allowed) instead of
    the flat boxscore, which has no per-inning data."""
    prop_type = canonical_stat(prop_type)
    if not game_date or prop_type not in gradeable_prop_types():
        return None
    try:
        player_id = fetch_player_id(player or "", team=team)
        if not player_id:
            return None
        game_pk = find_game_pk(fetch_schedule(game_date), team)
        if not game_pk:
            return None
        if prop_type == INNING_RUNS_ALLOWED:
            return fetch_inning_runs_allowed(game_pk, player_id)
        return extract_value(fetch_boxscore(game_pk), player_id, prop_type)
    except Exception:
        return None


def main():
    client = BetsClient(open_bets_table())
    summary = settle_pending(client, fetch_value)
    print(f"Settled: {summary['settled']}  "
          f"Skipped (box score not posted yet): {summary['skipped']}")


if __name__ == "__main__":
    main()
