from edge.clv import pick_key, stamp_to_et_date, closing_lines, clv_for_pick

SNAP1 = {"captured_at": "2026-07-02T20:00:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "book": "Underdog"},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "book": "PrizePicks"},
]}
SNAP2 = {"captured_at": "2026-07-02T23:30:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.0, "book": "Underdog",
     "prob_over": 0.64, "lean": "OVER"},
    # Riley Greene pulled -> his game locked; SNAP1 holds his closing line
]}


def test_pick_key_normalizes_case_and_whitespace():
    assert pick_key(" Kevin Gausman ", "Strikeouts") == "kevin gausman|strikeouts"


def test_stamp_to_et_date_converts_utc_stamp_to_et_calendar_date():
    # 02:30 UTC on the 3rd = 22:30 ET on the 2nd -> slate date 2026-07-02
    assert stamp_to_et_date("lines/2026-07-03T02-30-00-000Z.json") == "2026-07-02"
    assert stamp_to_et_date("lines/2026-07-02T16-00-00-000Z.json") == "2026-07-02"


def test_stamp_to_et_date_none_on_junk():
    assert stamp_to_et_date("lines/not-a-stamp.json") is None
    assert stamp_to_et_date("board.json") is None


def test_closing_lines_keeps_last_appearance():
    closing = closing_lines([SNAP1, SNAP2])
    assert closing["kevin gausman|strikeouts"] == {"line": 7.0, "captured_at": "2026-07-02T23:30:00Z",
                                                    "prob_over": 0.64, "lean": "OVER"}
    assert closing["riley greene|total bases"] == {"line": 1.5, "captured_at": "2026-07-02T20:00:00Z"}


def _pick(direction, line, player="Kevin Gausman", prop="Strikeouts"):
    return {"Player": player, "Prop Type": prop, "Line": line, "Direction": direction}


def test_clv_positive_when_over_line_rises():
    patch = clv_for_pick(_pick("Over", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch == {"Closing Line": 7.0, "CLV": 0.5, "Closing Captured At": "2026-07-02T23:30:00Z",
                     "Model P(over)": 0.64, "Baseline Lean": "Over"}


def test_closing_lines_carries_model_view_when_present():
    closing = closing_lines([SNAP1, SNAP2])
    assert closing["kevin gausman|strikeouts"]["prob_over"] == 0.64
    assert closing["kevin gausman|strikeouts"]["lean"] == "OVER"
    assert "prob_over" not in closing["riley greene|total bases"]   # SNAP1 had no model keys


def test_clv_patch_includes_model_backfill():
    patch = clv_for_pick(_pick("Over", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch["Model P(over)"] == 0.64
    assert patch["Baseline Lean"] == "Over"


def test_clv_patch_omits_model_keys_when_snapshot_lacks_them():
    patch = clv_for_pick(_pick("Over", 1.0, player="Riley Greene", prop="Total Bases"),
                         closing_lines([SNAP1, SNAP2]))
    assert "Model P(over)" not in patch
    assert "Baseline Lean" not in patch


def test_neutral_lean_is_not_written():
    snap = {"captured_at": "t", "props": [{"player": "A", "prop_type": "Hits",
                                           "line": 1.5, "prob_over": 0.51, "lean": "lean"}]}
    patch = clv_for_pick(_pick("Over", 1.5, player="A", prop="Hits"), closing_lines([snap]))
    assert patch["Model P(over)"] == 0.51
    assert "Baseline Lean" not in patch    # neutral "lean" -> field left blank per spec


def test_clv_negative_when_under_line_rises():
    patch = clv_for_pick(_pick("Under", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch["CLV"] == -0.5


def test_clv_zero_when_line_never_moved_is_real_data():
    patch = clv_for_pick(_pick("Over", 7.0), closing_lines([SNAP1, SNAP2]))
    assert patch["CLV"] == 0.0


def test_clv_none_when_prop_never_snapshotted_or_line_missing():
    closing = closing_lines([SNAP1, SNAP2])
    assert clv_for_pick(_pick("Over", 6.5, player="Nobody"), closing) is None
    assert clv_for_pick(_pick("Over", 0), closing) is None


from edge.clv import PicksClvClient, score_pending


class FakeTable:
    def __init__(self, records):
        self._records = records
        self.updates = []
        self.formula = None

    def all(self, formula=None):
        self.formula = formula
        return self._records

    def update(self, record_id, fields):
        self.updates.append((record_id, fields))


def _rec(rec_id, player, prop, line, direction, game_date="2026-07-02"):
    return {"id": rec_id, "fields": {"Player": player, "Prop Type": prop, "Line": line,
                                     "Direction": direction, "Game Date": game_date}}


def test_get_unscored_formula_uses_text_sentinel_and_dates():
    t = FakeTable([])
    PicksClvClient(t).get_unscored(["2026-07-01", "2026-07-02"])
    assert "{Closing Captured At}=''" in t.formula
    assert "{Game Date}='2026-07-01'" in t.formula and "{Game Date}='2026-07-02'" in t.formula
    assert "{Line}>0" in t.formula


def test_score_pending_writes_scored_counts_pending_and_skipped():
    recs = [
        _rec("r1", "Kevin Gausman", "Strikeouts", 6.5, "Over"),   # scorable -> +0.5
        _rec("r2", "Nobody", "Hits", 1.5, "Over"),                # never snapshotted -> pending
        _rec("r3", "Kevin Gausman", "Strikeouts", 0, "Over"),     # no logged line -> skipped
    ]
    t = FakeTable(recs)
    summary = score_pending(PicksClvClient(t), ["2026-07-02"], [SNAP1, SNAP2])
    assert summary == {"scored": 1, "pending": 1, "skipped": 1}
    assert t.updates == [("r1", {"Closing Line": 7.0, "CLV": 0.5,
                                 "Closing Captured At": "2026-07-02T23:30:00Z",
                                 "Model P(over)": 0.64, "Baseline Lean": "Over"})]


from edge.clv import snapshot_paths_for_dates
from edge.clv_fields import ensure_clv_fields


def test_snapshot_paths_filters_by_et_date_and_sorts():
    paths = [
        "lines/2026-07-03T02-30-00-000Z.json",   # 22:30 ET on the 2nd -> in
        "lines/2026-07-02T16-00-00-000Z.json",   # noon ET on the 2nd -> in
        "lines/2026-07-01T20-00-00-000Z.json",   # the 1st -> out
        "board.json",                             # not a snapshot -> out
    ]
    got = snapshot_paths_for_dates(paths, {"2026-07-02"})
    assert got == ["lines/2026-07-02T16-00-00-000Z.json", "lines/2026-07-03T02-30-00-000Z.json"]


class FakeHttp:
    """Stub for the two Metadata API calls ensure_clv_fields makes."""
    def __init__(self, existing_fields):
        self.posted = []
        self._existing = existing_fields

    def get(self, url, headers=None, timeout=None):
        return _Resp(200, {"tables": [{"id": "tblOW46BXyD7XyNlF",
                                       "fields": [{"name": n} for n in self._existing]}]})

    def post(self, url, headers=None, json=None, timeout=None):
        self.posted.append(json)
        return _Resp(200, {"id": "fldNEW"})


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def test_ensure_clv_fields_creates_only_missing():
    http = FakeHttp(existing_fields=["Player", "CLV"])   # CLV already there
    created = ensure_clv_fields("key", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Closing Line", "Closing Captured At", "Edge Type", "Key Factors",
                       "Reasoning", "Blind Projection", "Model P(over)", "Baseline Lean"]
    assert {p["name"] for p in http.posted} == {"Closing Line", "Closing Captured At",
                                                 "Edge Type", "Key Factors", "Reasoning",
                                                 "Blind Projection", "Model P(over)",
                                                 "Baseline Lean"}


def test_ensure_clv_fields_noop_when_all_exist():
    http = FakeHttp(existing_fields=["Closing Line", "CLV", "Closing Captured At",
                                     "Edge Type", "Key Factors", "Reasoning",
                                     "Blind Projection", "Model P(over)", "Baseline Lean"])
    assert ensure_clv_fields("key", "b", "tblOW46BXyD7XyNlF", http=http) == []
    assert http.posted == []


from edge.clv_fields import PROVENANCE_FIELDS, KEY_FACTORS


def test_provenance_field_specs_match_the_contract():
    by_name = {f["name"]: f for f in PROVENANCE_FIELDS}
    assert set(by_name) == {"Edge Type", "Key Factors", "Reasoning",
                            "Blind Projection", "Model P(over)", "Baseline Lean"}
    assert by_name["Edge Type"]["type"] == "singleSelect"
    assert [c["name"] for c in by_name["Edge Type"]["options"]["choices"]] == \
        ["Structural", "Situational", "Statistical", "Market", "Other"]
    assert by_name["Key Factors"]["type"] == "multipleSelects"
    assert [c["name"] for c in by_name["Key Factors"]["options"]["choices"]] == KEY_FACTORS
    assert len(KEY_FACTORS) == 12
    assert by_name["Reasoning"]["type"] == "multilineText"
    assert by_name["Blind Projection"] == {"name": "Blind Projection", "type": "number",
                                           "options": {"precision": 2}}
    assert by_name["Baseline Lean"]["options"]["choices"] == [{"name": "Over"}, {"name": "Under"}]


def test_ensure_creates_missing_provenance_fields_too():
    # All 3 CLV fields exist; all 6 provenance fields are missing -> exactly 6 creates.
    http = FakeHttp(existing_fields=["Closing Line", "CLV", "Closing Captured At"])
    created = ensure_clv_fields("key", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Edge Type", "Key Factors", "Reasoning",
                       "Blind Projection", "Model P(over)", "Baseline Lean"]


from edge.clv_fields import ensure_decision_fields


def test_decision_fields_created_when_missing():
    http = FakeHttp(existing_fields=["Player", "Reveal Delta"])
    created = ensure_decision_fields("k", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Model Agreement", "Data Gaps Hit"]
    ma = next(p for p in http.posted if p["name"] == "Model Agreement")
    assert [c["name"] for c in ma["options"]["choices"]] == ["agrees", "disagrees", "no_model"]


def test_decision_fields_noop_when_all_exist():
    http = FakeHttp(existing_fields=["Reveal Delta", "Model Agreement", "Data Gaps Hit"])
    assert ensure_decision_fields("k", "b", "tblOW46BXyD7XyNlF", http=http) == []


from edge.clv_run_cli import _decision_field_ids


class _SchemaHttp:
    """Stub for the single Metadata API read _decision_field_ids makes."""
    def __init__(self, fields):
        self._fields = fields

    def get(self, url, headers=None, timeout=None):
        return _Resp(200, {"tables": [{"id": "tblPicks", "fields": self._fields}]})


def test_decision_field_ids_maps_names_to_ids():
    http = _SchemaHttp([{"name": "Reveal Delta", "id": "fldRD"},
                        {"name": "Model Agreement", "id": "fldMA"},
                        {"name": "Data Gaps Hit", "id": "fldDG"},
                        {"name": "Player", "id": "fldP"}])
    assert _decision_field_ids("k", "app", "tblPicks", http=http) == {
        "Reveal Delta": "fldRD", "Model Agreement": "fldMA", "Data Gaps Hit": "fldDG"}


def test_decision_field_ids_none_for_absent_field():
    http = _SchemaHttp([{"name": "Reveal Delta", "id": "fldRD"}])
    assert _decision_field_ids("k", "app", "tblPicks", http=http) == {
        "Reveal Delta": "fldRD", "Model Agreement": None, "Data Gaps Hit": None}
