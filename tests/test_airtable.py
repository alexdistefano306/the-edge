from edge.airtable import AirtableClient


class FakeTable:
    def __init__(self):
        self.created = []
        self.updated = []
        self._rows = []

    def create(self, fields):
        rec = {"id": f"rec{len(self.created)}", "fields": fields}
        self.created.append(rec)
        return rec

    def all(self, formula=None):
        self.last_formula = formula
        return self._rows

    def update(self, rec_id, fields):
        self.updated.append((rec_id, fields))
        return {"id": rec_id, "fields": fields}


def test_log_pick_maps_fields():
    t = FakeTable()
    client = AirtableClient(t)
    client.log_pick({
        "player": "Tarik Skubal", "sport": "MLB", "prop_type": "Strikeouts",
        "line": 6.5, "direction": "OVER", "confidence": 64,
        "team": "Detroit Tigers", "opponent": "Cleveland Guardians",
        "game_date": "2026-06-21", "pick_date": "2026-06-21",
        "model_version": "v3.0", "notes": "blind proj 7.4; opp 24.5% K",
    })
    f = t.created[0]["fields"]
    assert f["Player"] == "Tarik Skubal"
    assert f["Result"] == "Pending"
    assert f["Direction"] == "OVER"


def test_get_ungraded_filters_mlb_pending():
    t = FakeTable()
    t._rows = [{"id": "rec1", "fields": {"Player": "X", "Sport": "MLB",
               "Result": "Pending", "Line": 6.5, "Direction": "OVER"}}]
    client = AirtableClient(t)
    rows = client.get_ungraded("MLB")
    assert "MLB" in t.last_formula and "Pending" in t.last_formula
    assert rows[0]["id"] == "rec1"


def test_set_grade_writes_result_and_actual():
    t = FakeTable()
    client = AirtableClient(t)
    client.set_grade("rec1", "Win", 7)
    assert t.updated[0] == ("rec1", {"Result": "Win", "Actual Value": 7})
