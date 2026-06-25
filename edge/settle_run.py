"""Auto-settle pending Bets slips from MLB box scores (Build 2b). Pure orchestration,
mirroring edge/grade_run: the live box-score lookup is injected as `fetch_value` so the
settlement loop is testable without network. The CLI (edge/settle_run_cli) supplies the
real fetcher built from edge/data/mlb."""
from edge.ledger import leg_hit, settle_slip


def leg_outcome(leg, game_date, *, fetch_value):
    """Grade one leg. `fetch_value(player, team, prop_type, game_date)` returns the
    player's actual stat for that game, or None if the box score isn't available yet.
    Returns True/False (hit/miss) or None when the value can't be fetched."""
    actual = fetch_value(leg.get("player", ""), leg.get("team"), leg.get("prop_type"), game_date)
    if actual is None:
        return None
    return leg_hit(actual, leg.get("line"), leg.get("side", "over"))


def settle_pending(client, fetch_value):
    """Settle every Pending slip whose legs can all be graded. Returns counts:
    `settled` (clean Win/Loss written), `flagged` (Flex partial left Pending for manual),
    `skipped` (a leg's box score isn't posted yet — retried on the next run)."""
    settled = flagged = skipped = 0
    for rec in client.get_pending():
        f = rec.get("fields", {})
        legs = client.parse_legs(rec)
        if not legs:
            skipped += 1
            continue
        game_date = f.get("Date")
        outcomes = [leg_outcome(l, game_date, fetch_value=fetch_value) for l in legs]
        if any(o is None for o in outcomes):
            skipped += 1            # a box score isn't posted yet; retry next run
            continue
        result, hits, pl = settle_slip(
            f.get("Platform"), f.get("Play Type"), int(f.get("Size") or len(legs)),
            float(f.get("Stake") or 0), float(f.get("Multiplier") or 0), outcomes,
        )
        if pl is None:
            flagged += 1            # Flex partial: leave Pending for manual settle
            continue
        client.settle(rec["id"], result, hits, pl)
        settled += 1
    return {"settled": settled, "flagged": flagged, "skipped": skipped}
