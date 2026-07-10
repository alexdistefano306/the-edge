from edge.digest import build_message

BOARD = {"generated_at": "2026-07-09T21:00:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "in_focus": True,
     "projection": {"lean": "OVER", "prob_over": 0.63}, "edge": {"best": {"edge": 0.081}}},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "in_focus": True,
     "projection": {"lean": "UNDER", "prob_over": 0.41}, "edge": {"best": {"edge": 0.042}}},
    {"player": "Bench Guy", "prop_type": "Hits", "line": 0.5, "in_focus": False,
     "projection": {"lean": "OVER", "prob_over": 0.55}, "edge": {"best": {"edge": 0.01}}},
]}
EV = {"sources": {"pinnacle": {"ok": True}, "fanduel": {"ok": True}, "dk": {"ok": False}},
      "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "side": "over",
     "dfs_platform": "Underdog", "market_edge": 0.052, "line_match": True},
    {"player": "Low Edge", "prop_type": "Hits", "line": 1.5, "side": "over",
     "dfs_platform": "Underdog", "market_edge": 0.012, "line_match": True},
]}


def test_message_has_focus_top_and_ev_section():
    msg = build_message(BOARD, EV, "https://dash.example")
    assert "2 in focus" in msg
    assert "Kevin Gausman Strikeouts OVER" in msg and "+8.1" in msg
    assert "Market EV" in msg and "+5.2" in msg
    assert "Low Edge" not in msg                      # below +3.0 threshold
    assert "https://dash.example" in msg
    assert len(msg) <= 2000


def test_missing_ev_omits_section_and_missing_board_degrades():
    msg = build_message(BOARD, None, "u")
    assert "Market EV" not in msg
    assert "no board published" in build_message(None, EV, "u").lower()


def test_truncates_to_discord_cap():
    big = {"generated_at": "t", "props": [dict(BOARD["props"][0], player=f"Player {i}",
           in_focus=True) for i in range(200)]}
    assert len(build_message(big, None, "u")) <= 2000


def test_negative_edge_formats_with_single_minus_sign():
    board = {"generated_at": "t", "props": [
        {"player": "Fading Guy", "prop_type": "Hits", "line": 1.5, "in_focus": True,
         "projection": {"lean": "UNDER", "prob_over": 0.30}, "edge": {"best": {"edge": -0.045}}},
    ]}
    msg = build_message(board, None, "u")
    assert "-4.5" in msg
    assert "+-" not in msg


def test_zero_edge_sorts_between_positive_and_negative_not_treated_as_missing():
    board = {"generated_at": "t", "props": [
        {"player": "Plus Guy", "prop_type": "Hits", "line": 1.5, "in_focus": True,
         "projection": {"lean": "OVER", "prob_over": 0.55}, "edge": {"best": {"edge": 0.05}}},
        {"player": "Zero Guy", "prop_type": "Hits", "line": 1.5, "in_focus": True,
         "projection": {"lean": "OVER", "prob_over": 0.50}, "edge": {"best": {"edge": 0.0}}},
        {"player": "Neg Guy", "prop_type": "Hits", "line": 1.5, "in_focus": True,
         "projection": {"lean": "UNDER", "prob_over": 0.45}, "edge": {"best": {"edge": -0.02}}},
    ]}
    msg = build_message(board, None, "u")
    assert "Zero Guy" in msg
    assert "Neg Guy" in msg
    assert msg.index("Zero Guy") < msg.index("Neg Guy")
