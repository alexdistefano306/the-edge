"""Tests for the Supabase-backed pick/bet store (edge/pick_store). No live network:
a FakeRest records the PostgREST calls and returns canned column-keyed rows, so the
store's display-name<->column translation and record shaping are exercised end-to-end."""
import json

import pytest

from edge.pick_store import (
    PicksStore, BetsStore, SupabaseRest,
    PICKS_COLUMNS, BETS_COLUMNS, open_picks_store, open_bets_store,
)


class FakeRest:
    """Records select/insert/update calls; returns queued rows for reads and echoes
    writes back as a representation row (PostgREST return=representation)."""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.selects = []
        self.inserts = []
        self.updates = []

    def select(self, table, params):
        self.selects.append((table, params))
        return list(self.rows)

    def insert(self, table, row):
        self.inserts.append((table, row))
        return {"id": "row-new", **row}

    def update(self, table, row_id, patch):
        self.updates.append((table, row_id, patch))
        return {"id": row_id, **patch}


# --------------------------------------------------------------------------- picks

def test_log_pick_maps_to_columns_and_returns_record():
    rest = FakeRest()
    store = PicksStore(rest)
    rec = store.log_pick({
        "player": "Tarik Skubal", "sport": "MLB", "prop_type": "Strikeouts",
        "line": 6.5, "direction": "Over", "confidence": 64,
        "team": "Detroit Tigers", "opponent": "Cleveland Guardians",
        "game_date": "2026-06-21", "pick_date": "2026-06-21",
        "model_version": "v3.8", "notes": "blind proj 7.4",
    })
    table, row = rest.inserts[0]
    assert table == "picks"
    assert row["player"] == "Tarik Skubal"
    assert row["prop_type"] == "Strikeouts"       # display -> column
    assert row["confidence_pct"] == 64            # "confidence" -> confidence_pct
    assert row["result"] == "Pending"
    # Returned record is Airtable-shaped: id lifted out, fields by display name.
    assert rec["id"] == "row-new"
    assert rec["fields"]["Player"] == "Tarik Skubal"
    assert rec["fields"]["Confidence %"] == 64


def test_log_pick_drops_none_optionals_and_defaults_model_version():
    rest = FakeRest()
    PicksStore(rest).log_pick({
        "player": "X", "sport": "MLB", "prop_type": "Hits", "line": 1.5,
        "direction": "Under",  # no team/opponent/confidence/pick_date/notes given
    })
    _, row = rest.inserts[0]
    assert "team" not in row and "opponent" not in row and "confidence_pct" not in row
    assert row["model_version"] == "v3.0"         # default preserved from old client
    assert row["notes"] == ""                     # notes default "" is kept (not None)


def test_get_ungraded_filters_sport_and_pending():
    rest = FakeRest(rows=[{"id": "r1", "player": "X", "sport": "MLB",
                           "result": "Pending", "line": 6.5, "direction": "Over"}])
    rows = PicksStore(rest).get_ungraded("MLB")
    assert rest.selects[0] == ("picks", {"sport": "eq.MLB", "result": "eq.Pending"})
    assert rows[0]["id"] == "r1"
    assert rows[0]["fields"]["Sport"] == "MLB"
    assert rows[0]["fields"]["Line"] == 6.5


def test_set_grade_writes_result_and_actual_value():
    rest = FakeRest()
    PicksStore(rest).set_grade("r1", "Win", 7)
    assert rest.updates[0] == ("picks", "r1", {"result": "Win", "actual_value": 7})


def test_set_grade_none_actual_writes_null_for_void():
    rest = FakeRest()
    PicksStore(rest).set_grade("r1", "Void", None)
    assert rest.updates[0] == ("picks", "r1", {"result": "Void", "actual_value": None})


def test_get_unscored_uses_is_null_line_and_date_in():
    rest = FakeRest()
    PicksStore(rest).get_unscored(["2026-07-01", "2026-07-02"])
    _, params = rest.selects[0]
    assert params["closing_captured_at"] == "is.null"   # real nullable, not '' sentinel
    assert params["line"] == "gt.0"
    assert params["game_date"] == "in.(2026-07-01,2026-07-02)"


def test_write_translates_clv_patch_display_names():
    rest = FakeRest()
    PicksStore(rest).write("r1", {"Closing Line": 7.0, "CLV": 0.5,
                                  "Closing Captured At": "2026-07-02T23:30:00Z",
                                  "Model P(over)": 0.64, "Baseline Lean": "Over"})
    _, _, patch = rest.updates[0]
    assert patch == {"closing_line": 7.0, "clv": 0.5,
                     "closing_captured_at": "2026-07-02T23:30:00Z",
                     "model_p_over": 0.64, "baseline_lean": "Over"}


def test_write_unknown_field_raises():
    with pytest.raises(KeyError):
        PicksStore(FakeRest()).write("r1", {"Not A Field": 1})


def test_won_lost_picks_filters_win_loss_and_shapes_records():
    rest = FakeRest(rows=[{"id": "r1", "result": "Win", "clv": 0.5,
                           "key_factors": ["platoon", "park"], "prop_type": "Hits"}])
    rows = PicksStore(rest).won_lost_picks()
    assert rest.selects[0] == ("picks", {"result": "in.(Win,Loss)"})
    assert rows[0]["fields"]["Key Factors"] == ["platoon", "park"]   # text[] -> list
    assert rows[0]["fields"]["Result"] == "Win"


def test_record_drops_null_columns_like_airtable():
    rest = FakeRest(rows=[{"id": "r1", "sport": "MLB", "result": "Pending",
                           "closing_captured_at": None, "notes": None}])
    rec = PicksStore(rest).get_ungraded("MLB")[0]
    assert "Closing Captured At" not in rec["fields"]   # NULL omitted, mirrors Airtable
    assert "Notes" not in rec["fields"]
    assert "id" not in rec["fields"]                    # id lifted out of fields


# ---------------------------------------------------------------------------- bets

def _bets_row(rec_id, legs, **extra):
    row = {"id": rec_id, "result": "Pending", "platform": "Underdog",
           "play_type": "Power", "size": len(legs), "stake": 20, "multiplier": 3.5,
           "legs": legs}
    row.update(extra)
    return row


def test_get_pending_filters_pending():
    rest = FakeRest(rows=[_bets_row("b1", [{"player": "A", "line": 6.5}])])
    rows = BetsStore(rest).get_pending()
    assert rest.selects[0] == ("bets", {"result": "eq.Pending"})
    assert rows[0]["id"] == "b1"
    assert rows[0]["fields"]["Platform"] == "Underdog"


def test_parse_legs_reads_jsonb_list_directly():
    # jsonb column -> PostgREST returns a Python list already (no json.loads needed).
    legs = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "side": "over"}]
    rec = BetsStore(FakeRest()).parse_legs({"id": "b1", "fields": {"Legs": legs}})
    assert rec[0]["player"] == "A" and rec[0]["line"] == 6.5


def test_parse_legs_decodes_json_string_and_empty():
    store = BetsStore(FakeRest())
    legs = [{"player": "A", "line": 6.5}]
    assert store.parse_legs({"fields": {"Legs": json.dumps(legs)}})[0]["line"] == 6.5
    assert store.parse_legs({"fields": {}}) == []
    assert store.parse_legs({"fields": {"Legs": ""}}) == []


def test_settle_writes_result_hits_pl_auto():
    rest = FakeRest()
    BetsStore(rest).settle("b1", "Win", 2, 60.89)
    assert rest.updates[0] == ("bets", "b1",
                               {"result": "Win", "hits": 2,
                                "actual_pl": 60.89, "settled_by": "auto"})


def test_settle_omits_pl_and_stamp_when_none():
    rest = FakeRest()
    BetsStore(rest).settle("b1", "Partial", 3, None)
    _, _, patch = rest.updates[0]
    assert patch == {"result": "Partial", "hits": 3}
    assert "actual_pl" not in patch and "settled_by" not in patch


# ---------------------------------------------------------- config gate & transport

def test_from_env_raises_when_unset(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    with pytest.raises(RuntimeError) as e:
        SupabaseRest.from_env()
    assert "configure Supabase" in str(e.value)


def test_open_factories_raise_without_creds(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    with pytest.raises(RuntimeError):
        open_picks_store()
    with pytest.raises(RuntimeError):
        open_bets_store()


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = json.dumps(body)

    def json(self):
        return self._body


class _RecordingHttp:
    def __init__(self, body):
        self._body = body
        self.calls = []

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls.append(("get", url, headers, params))
        return _Resp(200, self._body)

    def post(self, url, headers=None, json=None, timeout=None):
        self.calls.append(("post", url, headers, json))
        return _Resp(201, [json])

    def patch(self, url, headers=None, params=None, json=None, timeout=None):
        self.calls.append(("patch", url, headers, params, json))
        return _Resp(200, [json])


def test_supabase_rest_builds_rest_url_and_auth_headers():
    http = _RecordingHttp(body=[{"id": "r1"}])
    rest = SupabaseRest("https://proj.supabase.co/", "svc-key", http=http)
    rest.select("picks", {"result": "eq.Pending"})
    method, url, headers, params = http.calls[0]
    assert url == "https://proj.supabase.co/rest/v1/picks"   # trailing slash trimmed
    assert headers["apikey"] == "svc-key"
    assert headers["Authorization"] == "Bearer svc-key"
    assert params == {"result": "eq.Pending"}


def test_supabase_rest_update_sends_id_eq_filter_and_representation():
    http = _RecordingHttp(body=[{"id": "r1", "result": "Win"}])
    rest = SupabaseRest("https://proj.supabase.co", "k", http=http)
    rest.update("picks", "r1", {"result": "Win"})
    method, url, headers, params, body = http.calls[0]
    assert method == "patch"
    assert params == {"id": "eq.r1"}
    assert headers["Prefer"] == "return=representation"


def test_supabase_rest_raises_on_error_status():
    class _ErrHttp:
        def get(self, url, headers=None, params=None, timeout=None):
            return _Resp(403, {"message": "permission denied"})

    rest = SupabaseRest("https://p.supabase.co", "k", http=_ErrHttp())
    with pytest.raises(RuntimeError) as e:
        rest.select("picks", {})
    assert "403" in str(e.value)


def test_column_maps_are_bijective():
    # Every display name maps to a unique column and back (no silent collisions).
    assert len(PICKS_COLUMNS) == len(set(PICKS_COLUMNS.values()))
    assert len(BETS_COLUMNS) == len(set(BETS_COLUMNS.values()))
