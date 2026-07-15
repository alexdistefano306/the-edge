from edge.grading import determine_result, VOID


def grade_pending(client, fetch_actual, sport="MLB"):
    """Grade all Pending picks for a sport. `fetch_actual(fields)` returns the
    player's real stat (float), None if the box score isn't available yet, or
    the `grading.VOID` sentinel to settle the pick "Void" (a retired/walkover
    match not unequivocally determined at stoppage, spec §6.2/B1).

      * None  -> skip (stays Pending, retried next run) -- unchanged.
      * VOID  -> settle "Void"; the recorded Actual Value is None (the sentinel
                 is not a serializable stat value), same write shape as Win/Loss.
      * numeric -> determine_result -> Win/Loss/Push -- unchanged.

    Every existing MLB/WNBA fetch_actual returns numeric/None only, so their
    behavior is byte-identical (the VOID branch never fires for them)."""
    graded, skipped = 0, 0
    for row in client.get_ungraded(sport):
        fields = row["fields"]
        actual = fetch_actual(fields)
        if actual is None:
            skipped += 1
            continue
        result = determine_result(fields.get("Direction"), fields.get("Line"), actual)
        recorded = None if actual is VOID else actual
        client.set_grade(row["id"], result, recorded)
        graded += 1
    return {"graded": graded, "skipped": skipped}
