from edge.grade_run import grade_pending


class FakeClient:
    def __init__(self, rows):
        self._rows = rows
        self.grades = []

    def get_ungraded(self, sport="MLB"):
        return self._rows

    def set_grade(self, rec_id, result, actual):
        self.grades.append((rec_id, result, actual))


def test_grades_win_and_writes_back():
    rows = [{"id": "rec1", "fields": {"Direction": "OVER", "Line": 6.5,
             "Player": "Skubal", "Prop Type": "Strikeouts"}}]
    client = FakeClient(rows)
    summary = grade_pending(client, fetch_actual=lambda f: 8)
    assert client.grades == [("rec1", "Win", 8)]
    assert summary["graded"] == 1


def test_skips_when_actual_unavailable():
    rows = [{"id": "rec1", "fields": {"Direction": "OVER", "Line": 6.5,
             "Player": "Skubal", "Prop Type": "Strikeouts"}}]
    client = FakeClient(rows)
    summary = grade_pending(client, fetch_actual=lambda f: None)
    assert client.grades == []
    assert summary["skipped"] == 1
