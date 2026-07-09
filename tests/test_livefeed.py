from edge.livefeed import LIVE_HIGHLIGHT, alert_key, update_alerts, context_line


def _row(edge=0.05, player="Kevin Gausman", prop="Strikeouts", line=7.5, side="over"):
    return {"player": player, "prop_type": prop, "line": line, "side": side,
            "dfs_platform": "Underdog", "dfs_breakeven": 0.5345,
            "consensus_p": 0.5345 + edge, "market_edge": edge,
            "books": ["pinnacle"], "line_match": True, "book_line": line}


def test_opens_at_threshold_updates_and_closes():
    alerts, opened, closed = update_alerts({}, [_row(0.05)], "t1")
    assert len(opened) == 1 and closed == []
    k = alert_key(_row())
    assert alerts[k]["opened_at"] == "t1" and alerts[k]["market_edge"] == 0.05

    alerts, opened, closed = update_alerts(alerts, [_row(0.06)], "t2")
    assert opened == [] and closed == []
    assert alerts[k]["market_edge"] == 0.06          # updated in place
    assert alerts[k]["opened_at"] == "t1"            # opening time preserved

    alerts, opened, closed = update_alerts(alerts, [_row(0.01)], "t3")
    assert alerts == {} and len(closed) == 1
    assert closed[0]["closed_at"] == "t3"


def test_below_threshold_never_opens():
    alerts, opened, _ = update_alerts({}, [_row(LIVE_HIGHLIGHT - 0.001)], "t1")
    assert alerts == {} and opened == []


def test_disappeared_row_closes():
    alerts, _, _ = update_alerts({}, [_row(0.05)], "t1")
    alerts, _, closed = update_alerts(alerts, [], "t2")
    assert alerts == {} and len(closed) == 1


LIVE_STATE = {"inning": 6, "half": "Bottom", "outs": 2,
              "player_stats": {"kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0,
                                                 "numberOfPitches": 82}}}


def test_context_line_pitcher_and_missing_player():
    assert context_line(_row(), LIVE_STATE) == "Ks 7 · 82 pitches · Bot 6, 2 out"
    assert context_line(_row(player="Nobody"), LIVE_STATE) is None
