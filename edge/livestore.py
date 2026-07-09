"""Append-only SQLite archive for live nights — the evaluation record. Every poll
snapshot and every alert open/close lands here, so live-feed CLV and alert hit
rates are computable later for every alert ever shown, bet or not."""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (ts TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS alerts (
  akey TEXT, opened_at TEXT, closed_at TEXT,
  player TEXT, prop_type TEXT, line REAL, side TEXT,
  consensus_p REAL, breakeven REAL, edge REAL, context TEXT
);
"""


def open_store(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def log_snapshot(conn, ts, kind, payload_dict):
    conn.execute("INSERT INTO snapshots VALUES (?, ?, ?)", (ts, kind, json.dumps(payload_dict)))
    conn.commit()


def _alert_row(a, closed_at=None):
    key = f"{str(a['player']).lower()}|{str(a['prop_type']).lower()}|{a['line']}|{a['side']}"
    return (key, a.get("opened_at"), closed_at, a["player"], a["prop_type"], a["line"], a["side"],
            a.get("consensus_p"), a.get("dfs_breakeven"), a.get("market_edge"), a.get("context"))


def log_alert_open(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", _alert_row(alert))
    conn.commit()


def log_alert_close(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 _alert_row(alert, closed_at=alert.get("closed_at")))
    conn.commit()


def night_summary(conn):
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {"snapshots": q("SELECT COUNT(*) FROM snapshots"),
            "alerts_opened": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NULL"),
            "alerts_closed": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NOT NULL")}
