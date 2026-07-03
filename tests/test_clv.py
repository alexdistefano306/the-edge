from edge.clv import pick_key, stamp_to_et_date, closing_lines, clv_for_pick

SNAP1 = {"captured_at": "2026-07-02T20:00:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "book": "Underdog"},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "book": "PrizePicks"},
]}
SNAP2 = {"captured_at": "2026-07-02T23:30:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.0, "book": "Underdog"},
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
    assert closing["kevin gausman|strikeouts"] == {"line": 7.0, "captured_at": "2026-07-02T23:30:00Z"}
    assert closing["riley greene|total bases"] == {"line": 1.5, "captured_at": "2026-07-02T20:00:00Z"}


def _pick(direction, line, player="Kevin Gausman", prop="Strikeouts"):
    return {"Player": player, "Prop Type": prop, "Line": line, "Direction": direction}


def test_clv_positive_when_over_line_rises():
    patch = clv_for_pick(_pick("Over", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch == {"Closing Line": 7.0, "CLV": 0.5, "Closing Captured At": "2026-07-02T23:30:00Z"}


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
