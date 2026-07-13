"""Training-dataset builder (pure): every archived closing row joined to its boxscore
label, features flattened, nullable where history predates capture. The Blob copy of
training.sqlite is canonical and rebuilt idempotently — the archives stay the source
of truth, this is just their learnable projection."""
import sqlite3

from edge.backtest import grade_row
from edge.calib import REALIZED
from edge.clv import pick_key

# Per-sport feature columns (F4). MLB keeps its 5 hitter features; other leagues carry
# their own once modelled — non-MLB rows None-fill the MLB feature columns. The MLB set
# stays exported as FEATURE_KEYS for back-compat (it defines the feature columns today).
FEATURE_KEYS_BY_LEAGUE = {
    "mlb": ["platoon_mult", "expected_pa", "park_factor", "opp_pitcher_factor", "opp_k_factor"],
}
FEATURE_KEYS = FEATURE_KEYS_BY_LEAGUE["mlb"]
COLUMNS = (["league", "date", "player_key", "prop_type", "book", "line", "prob_over",
            "lean", "mu"] + FEATURE_KEYS + ["actual_value", "outcome"])


def training_rows(closing, stats_by_date, league="mlb"):
    """Join archived closing rows to their box-score labels for `league` (default 'mlb'
    for back-compat). Grading + realized value are sourced from calib.REALIZED[league];
    feature columns are the MLB set, filled only for MLB rows and None elsewhere."""
    feat_keys = set(FEATURE_KEYS_BY_LEAGUE.get(league, []))
    extractors = REALIZED.get(league, {})
    rows = []
    for date in sorted(set(closing) & set(stats_by_date)):
        day_stats = stats_by_date[date]
        for row in closing[date].values():
            g = grade_row(row, day_stats, league)
            if g is None:
                continue
            stats = day_stats[str(row["player"]).lower().strip()]
            feats = row.get("features") or {}
            rows.append({
                "league": league,
                "date": date,
                "player_key": pick_key(row["player"], row["prop_type"]),
                "prop_type": row["prop_type"], "book": row.get("book"),
                "line": row["line"], "prob_over": row["prob_over"], "lean": row.get("lean"),
                "mu": row.get("mu"),
                **{k: (feats.get(k) if k in feat_keys else None) for k in FEATURE_KEYS},
                "actual_value": extractors[row["prop_type"]](stats),
                "outcome": g["outcome"],
            })
    return rows


def write_sqlite(rows, path):
    conn = sqlite3.connect(path)
    try:
        conn.execute("DROP TABLE IF EXISTS training")
        cols = ", ".join(f"{c} TEXT" if c in ("league", "date", "player_key", "prop_type",
                                              "book", "lean", "outcome") else f"{c} REAL"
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
