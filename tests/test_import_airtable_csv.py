"""Tests for the one-time Airtable-CSV -> Supabase importer (scripts/import_airtable_csv).
Exercises the display-name->column mapping, type coercion (numbers, key_factors text[],
legs jsonb, blanks -> dropped), and the dry-run/insert paths via a fake rest."""
import json

from scripts.import_airtable_csv import row_to_columns, import_csv


def test_row_to_columns_picks_maps_and_coerces():
    row = {
        "Player": "Aaron Judge", "Sport": "MLB", "Prop Type": "Hits", "Line": "1.5",
        "Direction": "Over", "Result": "Win", "Confidence %": "68%",
        "Actual Value": "2", "Key Factors": "platoon, park", "Blind Projection": "1.8",
        "Closing Captured At": "",   # blank -> dropped
        "Computed Junk": "ignored",  # not a schema column -> ignored
    }
    cols = row_to_columns(row, "picks")
    assert cols["player"] == "Aaron Judge"
    assert cols["prop_type"] == "Hits"
    assert cols["line"] == 1.5
    assert cols["confidence_pct"] == 68          # % stripped, int-coerced
    assert cols["actual_value"] == 2
    assert cols["key_factors"] == ["platoon", "park"]   # multi-select -> text[]
    assert cols["blind_projection"] == 1.8
    assert "closing_captured_at" not in cols     # blank dropped
    assert "Computed Junk" not in cols and "computed_junk" not in cols


def test_row_to_columns_bets_decodes_legs_json():
    legs = [{"player": "A", "line": 6.5, "side": "over"}]
    row = {"Date": "2026-06-25", "Platform": "Underdog", "Play Type": "Power",
           "Size": "2", "Stake": "20", "Multiplier": "3.5", "Result": "Pending",
           "Legs": json.dumps(legs)}
    cols = row_to_columns(row, "bets")
    assert cols["legs"] == legs                  # JSON blob -> jsonb (parsed list)
    assert cols["size"] == 2 and cols["stake"] == 20 and cols["multiplier"] == 3.5


class FakeRest:
    def __init__(self):
        self.inserts = []

    def insert(self, table, row):
        self.inserts.append((table, row))
        return {"id": "x", **row}


def test_import_csv_inserts_rows(tmp_path):
    p = tmp_path / "picks.csv"
    p.write_text("Player,Sport,Prop Type,Line,Direction,Result\n"
                 "Judge,MLB,Hits,1.5,Over,Pending\n"
                 "Soto,MLB,Total Bases,2.5,Under,Win\n", encoding="utf-8")
    rest = FakeRest()
    n = import_csv(str(p), "picks", rest=rest)
    assert n == 2
    assert rest.inserts[0][0] == "picks"
    assert rest.inserts[0][1]["player"] == "Judge"
    assert rest.inserts[1][1]["result"] == "Win"


def test_import_csv_dry_run_writes_nothing(tmp_path, capsys):
    p = tmp_path / "picks.csv"
    p.write_text("Player,Sport,Line\nJudge,MLB,1.5\n", encoding="utf-8")
    rest = FakeRest()
    n = import_csv(str(p), "picks", rest=rest, dry_run=True)
    assert n == 1
    assert rest.inserts == []                    # nothing written on a dry run
    assert "dry-run" in capsys.readouterr().out
