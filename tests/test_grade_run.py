from edge.grade_run import grade_pending
from edge.grading import VOID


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


# ---- B1 Void sentinel (spec §6.2): a retired/walkover match settles Void ----


def test_void_sentinel_settles_void_not_pending():
    # A fetch_actual returning grading.VOID settles the pick "Void" (counted as
    # graded, not skipped-to-Pending). The recorded Actual Value is None -- the
    # sentinel is not a serializable stat value.
    rows = [{"id": "rec1", "fields": {"Direction": "UNDER", "Line": 22.5,
             "Player": "Retired Guy", "Prop Type": "Total Games"}}]
    client = FakeClient(rows)
    summary = grade_pending(client, fetch_actual=lambda f: VOID)
    assert client.grades == [("rec1", "Void", None)]
    assert summary == {"graded": 1, "skipped": 0}


def test_none_still_skips_when_void_path_exists():
    # None remains the "not available yet" signal -> skipped/Pending, NOT Void
    # (the distinction B1 rests on).
    rows = [{"id": "rec1", "fields": {"Direction": "OVER", "Line": 6.5,
             "Player": "Skubal", "Prop Type": "Strikeouts"}}]
    client = FakeClient(rows)
    summary = grade_pending(client, fetch_actual=lambda f: None)
    assert client.grades == []
    assert summary == {"graded": 0, "skipped": 1}


def test_numeric_actual_unchanged_alongside_void_path():
    # The numeric path is untouched by the sentinel addition (MLB/WNBA behavior).
    rows = [{"id": "rec1", "fields": {"Direction": "OVER", "Line": 6.5,
             "Player": "Skubal", "Prop Type": "Strikeouts"}}]
    client = FakeClient(rows)
    summary = grade_pending(client, fetch_actual=lambda f: 8)
    assert client.grades == [("rec1", "Win", 8)]
    assert summary == {"graded": 1, "skipped": 0}
