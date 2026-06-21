import os

BASE_ID = "appZnLemex9T5mqfj"
TABLE_ID = "tblOW46BXyD7XyNlF"


def open_table():
    """Build a live pyairtable Table from AIRTABLE_API_KEY (PAT)."""
    from pyairtable import Table
    key = os.environ["AIRTABLE_API_KEY"]
    return Table(key, BASE_ID, TABLE_ID)


class AirtableClient:
    def __init__(self, table):
        self.table = table

    def log_pick(self, p):
        fields = {
            "Player": p["player"],
            "Sport": p["sport"],
            "Prop Type": p["prop_type"],
            "Line": p["line"],
            "Direction": p["direction"],
            "Result": "Pending",
            "Pick Date": p.get("pick_date"),
            "Game Date": p.get("game_date"),
            "Team": p.get("team"),
            "Opponent": p.get("opponent"),
            "Confidence %": p.get("confidence"),
            "Model Version": p.get("model_version", "v3.0"),
            "Notes": p.get("notes", ""),
        }
        fields = {k: v for k, v in fields.items() if v is not None}
        return self.table.create(fields)

    def get_ungraded(self, sport="MLB"):
        formula = f"AND({{Sport}}='{sport}', {{Result}}='Pending')"
        return self.table.all(formula=formula)

    def set_grade(self, record_id, result, actual):
        return self.table.update(record_id, {"Result": result, "Actual Value": actual})
