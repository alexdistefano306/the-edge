from edge.grading import determine_result


def grade_pending(client, fetch_actual, sport="MLB"):
    """Grade all Pending picks for a sport. `fetch_actual(fields)` returns the
    player's real stat (float) or None if the box score isn't available yet."""
    graded, skipped = 0, 0
    for row in client.get_ungraded(sport):
        fields = row["fields"]
        actual = fetch_actual(fields)
        if actual is None:
            skipped += 1
            continue
        result = determine_result(fields.get("Direction"), fields.get("Line"), actual)
        client.set_grade(row["id"], result, actual)
        graded += 1
    return {"graded": graded, "skipped": skipped}
