from edge.dataset import training_rows, write_sqlite, manifest
import sqlite3

CLOSING = {"2026-07-01": {
    "kevin gausman|strikeouts": {"player": "Kevin Gausman", "prop_type": "Strikeouts",
        "line": 6.5, "prob_over": 0.62, "lean": "OVER", "book": "Underdog", "mu": 6.9,
        "features": {"platoon_mult": None, "expected_pa": None, "park_factor": 0.98,
                     "opp_pitcher_factor": None, "opp_k_factor": 1.07}},
    "riley greene|total bases": {"player": "Riley Greene", "prop_type": "Total Bases",
        "line": 1.5, "prob_over": None, "lean": None, "book": "PrizePicks", "mu": None,
        "features": None},
    "nobody|hits": {"player": "Nobody", "prop_type": "Hits", "line": 1.5,
        "prob_over": 0.58, "lean": "OVER", "book": None, "mu": None, "features": None},
}}
STATS = {"2026-07-01": {"kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0},
                        "riley greene": {"strikeOuts": 0, "hits": 2, "totalBases": 3}}}


def test_training_rows_grades_and_flattens_features():
    rows = training_rows(CLOSING, STATS)
    assert len(rows) == 1                       # null-prob skipped; name-miss skipped
    r = rows[0]
    assert r["date"] == "2026-07-01" and r["player_key"] == "kevin gausman|strikeouts"
    assert r["outcome"] == "over" and r["actual_value"] == 7
    assert r["park_factor"] == 0.98 and r["opp_k_factor"] == 1.07
    assert r["platoon_mult"] is None and r["mu"] == 6.9 and r["book"] == "Underdog"


def test_write_sqlite_round_trip_and_idempotent():
    rows = training_rows(CLOSING, STATS)
    write_sqlite(rows, ":memory:") ; # smoke: no error
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), "t.sqlite")
    write_sqlite(rows, path)
    write_sqlite(rows, path)                    # rebuild, not append
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM training").fetchone()[0] == 1
    got = conn.execute("SELECT prop_type, outcome, prob_over FROM training").fetchone()
    assert got == ("Strikeouts", "over", 0.62)


def test_manifest():
    m = manifest(training_rows(CLOSING, STATS))
    assert m == {"rows": 1, "first": "2026-07-01", "last": "2026-07-01", "with_features": 1}


def test_training_rows_tags_league_mlb_by_default():
    # F4: every row carries a league; MLB callers (no league arg) get 'mlb'.
    rows = training_rows(CLOSING, STATS)
    assert rows[0]["league"] == "mlb"


def test_write_sqlite_has_league_column():
    rows = training_rows(CLOSING, STATS)
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), "t.sqlite")
    write_sqlite(rows, path)
    conn = sqlite3.connect(path)
    cols = [c[1] for c in conn.execute("PRAGMA table_info(training)")]
    assert "league" in cols
    assert conn.execute("SELECT league FROM training").fetchone()[0] == "mlb"


# A synthetic WNBA slate: flat ESPN box stats (points/rebounds/assists/threes), the
# same substrate calib.REALIZED['wnba'] extractors consume.
WNBA_CLOSING = {"2026-07-11": {"a'ja wilson|points": {
    "player": "A'ja Wilson", "prop_type": "Points", "line": 20.5, "prob_over": 0.55,
    "lean": "OVER", "book": "PrizePicks", "mu": 22.0, "features": None}}}
WNBA_STATS = {"2026-07-11": {"a'ja wilson": {"points": 24, "rebounds": 9,
                                             "assists": 5, "threes": 2}}}


def test_training_rows_wnba_none_fills_mlb_features_and_tags_league():
    rows = training_rows(WNBA_CLOSING, WNBA_STATS, league="wnba")
    assert len(rows) == 1
    r = rows[0]
    assert r["league"] == "wnba"
    assert r["outcome"] == "over" and r["actual_value"] == 24     # 24 vs 20.5, via registry
    # MLB hitter feature columns exist in the schema but are None for a non-MLB row.
    assert r["park_factor"] is None and r["platoon_mult"] is None
