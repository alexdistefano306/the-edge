import json

from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary


def _alert(**kw):
    a = {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.5, "side": "over",
         "consensus_p": 0.58, "dfs_breakeven": 0.5345, "market_edge": 0.046,
         "opened_at": "t1", "context": "Ks 7"}
    a.update(kw)
    return a


def test_snapshots_and_alerts_round_trip():
    conn = open_store(":memory:")
    log_snapshot(conn, "t1", "ud_live", {"props": 3})
    log_alert_open(conn, _alert())
    log_alert_close(conn, _alert(closed_at="t2"))
    s = night_summary(conn)
    assert s == {"snapshots": 1, "alerts_opened": 1, "alerts_closed": 1}
    row = conn.execute("SELECT kind, payload FROM snapshots").fetchone()
    assert row[0] == "ud_live" and json.loads(row[1]) == {"props": 3}
    closed = conn.execute("SELECT closed_at FROM alerts WHERE closed_at IS NOT NULL").fetchone()
    assert closed[0] == "t2"
