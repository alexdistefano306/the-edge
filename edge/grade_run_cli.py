"""CLI: grade pending MLB picks from box scores.

Run:  python -m edge.grade_run_cli

Requires AIRTABLE_API_KEY and live network access to statsapi.mlb.com.
If you are behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE to your
proxy's root CA bundle first (see README).
"""
from edge.airtable import open_table, AirtableClient
from edge.grade_run import grade_pending
from edge.data.mlb import (
    fetch_player_id,
    fetch_schedule,
    find_game_pk,
    fetch_boxscore,
    extract_boxscore_stat,
)

# Map an Airtable Prop Type to the MLB box-score stat key.
STAT_KEY = {
    "Strikeouts": "strikeOuts",
    "Hits": "hits",
    "Total Bases": "totalBases",
    "Home Runs": "homeRuns",
    "RBIs": "rbi",
    "Runs": "runs",
    "Walks Allowed": "baseOnBalls",
}


def fetch_actual(fields):
    """Resolve a logged pick to the player's real stat, or None if unavailable.

    Maps pick -> player_id (by name) -> game_pk (by team + game date) ->
    box score -> stat value. Returns None on any miss so the pick is simply
    retried on the next grading run.
    """
    stat_key = STAT_KEY.get(fields.get("Prop Type"))
    game_date = fields.get("Game Date")
    if not stat_key or not game_date:
        return None
    try:
        player_id = fetch_player_id(fields.get("Player", ""))
        if not player_id:
            return None
        games = fetch_schedule(game_date)
        game_pk = find_game_pk(games, fields.get("Team"))
        if not game_pk:
            return None
        box = fetch_boxscore(game_pk)
        return extract_boxscore_stat(box, player_id, stat_key)
    except Exception:
        return None


def main():
    client = AirtableClient(open_table())
    summary = grade_pending(client, fetch_actual)
    print(f"Graded: {summary['graded']}  Skipped (no box score yet): {summary['skipped']}")


if __name__ == "__main__":
    main()
