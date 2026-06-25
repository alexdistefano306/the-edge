import json
from edge.bets import BetsClient


class FakeTable:
    def __init__(self):
        self.updated = []
        self._rows = []

    def all(self, formula=None):
        self.last_formula = formula
        return self._rows

    def update(self, rec_id, fields):
        self.updated.append((rec_id, fields))
        return {"id": rec_id, "fields": fields}


def _row(rec_id, legs, **extra):
    fields = {
        "Result": "Pending", "Platform": "Underdog", "Play Type": "Power",
        "Size": len(legs), "Stake": 20, "Multiplier": 3.5, "Legs": json.dumps(legs),
    }
    fields.update(extra)
    return {"id": rec_id, "fields": fields}


def test_get_pending_filters_pending():
    t = FakeTable()
    t._rows = [_row("rec1", [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "side": "over"}])]
    rows = BetsClient(t).get_pending()
    assert "Pending" in t.last_formula
    assert rows[0]["id"] == "rec1"


def test_parse_legs_reads_json():
    t = FakeTable()
    legs = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "side": "over", "multiplier": 1}]
    parsed = BetsClient(t).parse_legs(_row("rec1", legs))
    assert parsed[0]["player"] == "A"
    assert parsed[0]["line"] == 6.5


def test_settle_writes_result_hits_pl_auto():
    t = FakeTable()
    BetsClient(t).settle("rec1", "Win", 2, 60.89)
    rec_id, fields = t.updated[0]
    assert rec_id == "rec1"
    assert fields["Result"] == "Win"
    assert fields["Hits"] == 2
    assert fields["Actual P/L"] == 60.89
    assert fields["Settled By"] == "auto"


def test_settle_omits_pl_when_none():
    # Flex partial flagged for manual: record Result/Hits but leave P/L + auto-stamp off.
    t = FakeTable()
    BetsClient(t).settle("rec1", "Partial", 3, None)
    _, fields = t.updated[0]
    assert "Actual P/L" not in fields
    assert fields.get("Settled By") != "auto"
