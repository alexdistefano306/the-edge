"""Training-dataset builder (pure): every archived closing row joined to its boxscore
label, features flattened, nullable where history predates capture. The Blob copy of
training.sqlite is canonical and rebuilt idempotently — the archives stay the source
of truth, this is just their learnable projection."""
import sqlite3

from edge.backtest import STAT_KEY, grade_row
from edge.clv import pick_key

FEATURE_KEYS = ["platoon_mult", "expected_pa", "park_factor",
                "opp_pitcher_factor", "opp_k_factor"]
COLUMNS = (["date", "player_key", "prop_type", "book", "line", "prob_over", "lean", "mu"]
           + FEATURE_KEYS + ["actual_value", "outcome"])


def training_rows(closing, stats_by_date):
    rows = []
    for date in sorted(set(closing) & set(stats_by_date)):
        day_stats = stats_by_date[date]
        for row in closing[date].values():
            g = grade_row(row, day_stats)
            if g is None:
                continue
            stats = day_stats[str(row["player"]).lower().strip()]
            feats = row.get("features") or {}
            rows.append({
                "date": date,
                "player_key": pick_key(row["player"], row["prop_type"]),
                "prop_type": row["prop_type"], "book": row.get("book"),
                "line": row["line"], "prob_over": row["prob_over"], "lean": row.get("lean"),
                "mu": row.get("mu"),
                **{k: feats.get(k) for k in FEATURE_KEYS},
                "actual_value": stats.get(STAT_KEY[row["prop_type"]], 0),
                "outcome": g["outcome"],
            })
    return rows


def write_sqlite(rows, path):
    conn = sqlite3.connect(path)
    try:
        conn.execute("DROP TABLE IF EXISTS training")
        cols = ", ".join(f"{c} TEXT" if c in ("date", "player_key", "prop_type", "book",
                                              "lean", "outcome") else f"{c} REAL"
                         for c in COLUMNS)
        conn.execute(f"CREATE TABLE training ({cols})")
        conn.executemany(
            f"INSERT INTO training VALUES ({', '.join('?' for _ in COLUMNS)})",
            [[r[c] for c in COLUMNS] for r in rows])
        conn.commit()
    finally:
        conn.close()


def manifest(rows):
    dates = sorted({r["date"] for r in rows})
    return {"rows": len(rows), "first": dates[0] if dates else None,
            "last": dates[-1] if dates else None,
            "with_features": sum(1 for r in rows
                                 if any(r[k] is not None for k in FEATURE_KEYS))}
