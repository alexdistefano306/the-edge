"""Calibration pipeline: closing-consensus extraction from ev/archive snapshots,
box-score grading joins, and dispersion fitting. All pure; fetchers are the
runners' problem."""
import math
import random

from edge.calib import (
    REALIZED,
    closing_consensus,
    cross_line_log_loss,
    fit_all,
    fit_dispersion,
    grade_observations,
    render_report,
    stamp_to_et_date,
)


def _board(props):
    return {"schema_version": 2, "props": props, "sources": {}, "unmatched_count": 0}


def _row(player, prop, line, p, league="wnba", line_match=True, **kw):
    r = {"player": player, "prop_type": prop, "line": line, "consensus_p": p,
         "line_match": line_match, "books": ["fanduel"], "side": "over"}
    if league is not None:
        r["league"] = league
    r.update(kw)
    return r


def test_stamp_to_et_date_converts_utc_evening_to_same_et_day():
    # 16:46 UTC on Jul 11 is 12:46 ET — same calendar day.
    assert stamp_to_et_date("ev/archive/2026-07-11T16-46-15-926Z.json") == "2026-07-11"


def test_stamp_to_et_date_rolls_utc_early_morning_back_one_et_day():
    # 02:30 UTC Jul 12 is 22:30 ET Jul 11 — the closing snapshot of the 11th.
    assert stamp_to_et_date("ev/archive/2026-07-12T02-30-00-000Z.json") == "2026-07-11"


def test_stamp_to_et_date_rejects_non_archive_paths():
    assert stamp_to_et_date("ev/ev_board.json") is None


def test_closing_consensus_last_snapshot_of_the_day_wins():
    early = _board([_row("A'ja Wilson", "Points", 24.5, 0.48)])
    late = _board([_row("A'ja Wilson", "Points", 24.5, 0.52)])
    out = closing_consensus({
        "ev/archive/2026-07-11T16-00-00-000Z.json": early,
        "ev/archive/2026-07-11T23-00-00-000Z.json": late,
    })
    obs = out["2026-07-11"]["wnba|a'ja wilson|Points|24.5"]
    assert obs["p_over"] == 0.52
    assert obs["player"] == "A'ja Wilson" and obs["line"] == 24.5


def test_closing_consensus_keeps_row_that_vanished_from_later_snapshot():
    # DFS pulls props at lock; the last snapshot CONTAINING the row is its close.
    early = _board([_row("A'ja Wilson", "Points", 24.5, 0.48),
                    _row("Angel Reese", "Rebounds", 11.5, 0.55)])
    late = _board([_row("A'ja Wilson", "Points", 24.5, 0.52)])
    out = closing_consensus({
        "ev/archive/2026-07-11T16-00-00-000Z.json": early,
        "ev/archive/2026-07-11T23-00-00-000Z.json": late,
    })
    assert out["2026-07-11"]["wnba|angel reese|Rebounds|11.5"]["p_over"] == 0.55


def test_closing_consensus_skips_gap_and_informational_rows():
    b = _board([
        _row("A'ja Wilson", "Points", 34.5, 0.31, line_match=False, line_gap=True),
        _row("Angel Reese", "Rebounds", 13.5, None, line_match=False),
        _row("Angel Reese", "Rebounds", 11.5, 0.55),
    ])
    out = closing_consensus({"ev/archive/2026-07-11T16-00-00-000Z.json": b})
    assert list(out["2026-07-11"]) == ["wnba|angel reese|Rebounds|11.5"]


def test_closing_consensus_defaults_missing_league_to_mlb():
    b = _board([_row("Shohei Ohtani", "Total Bases", 1.5, 0.53, league=None)])
    out = closing_consensus({"ev/archive/2026-07-09T20-00-00-000Z.json": b})
    assert "mlb|shohei ohtani|Total Bases|1.5" in out["2026-07-09"]


def test_closing_consensus_int_and_float_line_are_one_observation():
    # 24 vs 24.0 is a serialization accident, not two markets — the key must
    # coerce like the stored line does, or last-snapshot-wins silently breaks.
    early = _board([_row("A'ja Wilson", "Points", 24, 0.48)])
    late = _board([_row("A'ja Wilson", "Points", 24.0, 0.52)])
    out = closing_consensus({
        "ev/archive/2026-07-11T16-00-00-000Z.json": early,
        "ev/archive/2026-07-11T23-00-00-000Z.json": late,
    })
    day = out["2026-07-11"]
    assert list(day) == ["wnba|a'ja wilson|Points|24.0"]
    assert day["wnba|a'ja wilson|Points|24.0"]["p_over"] == 0.52


def test_mlb_realized_composites():
    stats = {"hits": 2, "runs": 1, "rbi": 3, "doubles": 1, "triples": 0,
             "homeRuns": 1, "totalBases": 7, "strikeOuts": 0, "stolenBases": 0}
    assert REALIZED["mlb"]["Hits+Runs+RBIs"](stats) == 6
    assert REALIZED["mlb"]["Singles"](stats) == 0          # 2 hits - 1 2B - 1 HR
    assert REALIZED["mlb"]["Total Bases"](stats) == 7
    assert REALIZED["mlb"]["Hits"](stats) == 2


def test_mlb_realized_returns_none_when_stat_keys_absent():
    # A pitcher's row has no batting keys; grading must drop, not zero-fill.
    assert REALIZED["mlb"]["Hits+Runs+RBIs"]({"strikeOuts": 7}) is None


def test_wnba_realized_singles_and_composites():
    s = {"points": 20, "rebounds": 9, "assists": 6, "threes": 3}
    assert REALIZED["wnba"]["Points"](s) == 20
    assert REALIZED["wnba"]["Rebounds"](s) == 9
    assert REALIZED["wnba"]["Assists"](s) == 6
    assert REALIZED["wnba"]["3-Pointers Made"](s) == 3
    assert REALIZED["wnba"]["Pts+Rebs+Asts"](s) == 35
    assert REALIZED["wnba"]["Pts+Rebs"](s) == 29
    assert REALIZED["wnba"]["Pts+Asts"](s) == 26
    assert REALIZED["wnba"]["Rebs+Asts"](s) == 15


def test_wnba_realized_returns_none_when_a_base_key_is_absent():
    # Same drop-on-absent-key semantics as MLB: a missing base key must yield None
    # (drop the row) rather than silently treating the gap as zero.
    assert REALIZED["wnba"]["Pts+Rebs+Asts"]({"points": 20, "rebounds": 9}) is None
    assert REALIZED["wnba"]["Rebounds"]({"points": 20}) is None


def test_grade_observations_joins_and_counts_misses():
    consensus = {"2026-07-11": {
        "mlb|shohei ohtani|Total Bases|1.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Shohei Ohtani",
            "prop_type": "Total Bases", "line": 1.5, "p_over": 0.53},
        "mlb|scratched guy|Hits|0.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Scratched Guy",
            "prop_type": "Hits", "line": 0.5, "p_over": 0.55},
        "mlb|shohei ohtani|Unmapped Prop|1.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Shohei Ohtani",
            "prop_type": "Unmapped Prop", "line": 1.5, "p_over": 0.50},
    }}
    stats = {"2026-07-11": {"shohei ohtani": {"hits": 2, "runs": 1, "rbi": 1,
                                              "doubles": 0, "triples": 0,
                                              "homeRuns": 1, "totalBases": 5}}}
    graded, misses = grade_observations(consensus, stats)
    assert len(graded) == 1
    assert graded[0]["actual"] == 5.0 and graded[0]["prop_type"] == "Total Bases"
    assert misses == {"player_missing": 1, "prop_unmapped": 1}


def _synthetic_rows(prop, mu, c, n, seed):
    """Rows whose (line, p_over) is EXACT for N(mu, c*sqrt(mu)) and whose actual
    is drawn from that same distribution — the estimator must recover c."""
    rng = random.Random(seed)
    rows = []
    sigma = c * math.sqrt(mu)
    for _ in range(n):
        line = round(mu + rng.uniform(-1.5, 1.5)) + 0.5
        z = (line - mu) / sigma
        p_over = 1.0 - 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        actual = max(0.0, rng.gauss(mu, sigma))
        rows.append({"prop_type": prop, "line": line, "p_over": p_over,
                     "actual": actual, "league": "wnba", "player": "x",
                     "date": "2026-07-11"})
    return rows


def test_fit_dispersion_recovers_known_c_on_synthetic_normal_data():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=400, seed=7)
    fit = fit_dispersion(rows, "Points")
    assert fit is not None and fit["n"] == 400
    assert abs(fit["c"] - 1.35) < 0.15          # sampling noise at n=400
    lo, hi = fit["ci90"]
    assert lo < 1.35 < hi


def test_fit_dispersion_gates_small_samples():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=49, seed=7)
    assert fit_dispersion(rows, "Points") is None
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=80, seed=7)
    assert fit_dispersion(rows, "Points")["provisional"] is True


def test_fit_dispersion_excludes_tail_prices():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=200, seed=7)
    rows.append({"prop_type": "Points", "line": 30.5, "p_over": 0.01,
                 "actual": 12, "league": "wnba", "player": "x", "date": "2026-07-11"})
    assert fit_dispersion(rows, "Points")["n"] == 200


def test_fit_all_groups_by_league_and_prop_type():
    rows = (_synthetic_rows("Points", 16.0, 1.35, 200, 1)
            + _synthetic_rows("Rebounds", 7.0, 1.1, 200, 2))
    out = fit_all(rows)   # both row-sets carry league='wnba'
    assert set(out) == {("wnba", "Points"), ("wnba", "Rebounds")}
    assert abs(out[("wnba", "Rebounds")]["c"] - 1.1) < 0.2


def test_fit_all_scopes_same_prop_across_leagues_separately():
    # THE core cross-contamination fix: LoL and CS2 BOTH use the canonical
    # 'Kills (Maps 1-2)' string. Grouping by prop_type alone would POOL both
    # leagues' realized variance into one fitted c; grouping by (league, prop_type)
    # yields TWO independent fits, each recovering its own league's c.
    lol_rows = _synthetic_rows("Kills (Maps 1-2)", 8.0, 1.10, 200, 11)
    for r in lol_rows:
        r["league"] = "lol"
    cs2_rows = _synthetic_rows("Kills (Maps 1-2)", 15.0, 1.60, 200, 12)
    for r in cs2_rows:
        r["league"] = "cs2"
    out = fit_all(lol_rows + cs2_rows)
    assert set(out) == {("lol", "Kills (Maps 1-2)"), ("cs2", "Kills (Maps 1-2)")}
    assert abs(out[("lol", "Kills (Maps 1-2)")]["c"] - 1.10) < 0.2
    assert abs(out[("cs2", "Kills (Maps 1-2)")]["c"] - 1.60) < 0.25


def test_cross_line_log_loss_scores_translated_pairs():
    # Same player+prop at two lines on one date -> one A->B translation scored
    # against the realized indicator at B. Output keyed by (league, prop).
    graded = [
        {"date": "2026-07-11", "league": "wnba", "player": "a", "prop_type": "Points",
         "line": 16.5, "p_over": 0.50, "actual": 20.0},
        {"date": "2026-07-11", "league": "wnba", "player": "a", "prop_type": "Points",
         "line": 19.5, "p_over": 0.31, "actual": 20.0},
    ]
    out = cross_line_log_loss(graded, {"wnba": {"Points": 1.35}})
    assert out[("wnba", "Points")]["n"] == 2            # A->B and B->A both scored
    assert 0.0 < out[("wnba", "Points")]["log_loss"] < 5.0


def test_cross_line_log_loss_skips_singletons():
    graded = [{"date": "2026-07-11", "league": "wnba", "player": "a",
               "prop_type": "Points", "line": 16.5, "p_over": 0.50, "actual": 20.0}]
    assert cross_line_log_loss(graded, {"wnba": {"Points": 1.35}}) == {}


def test_render_report_contains_paste_ready_dict_and_gates():
    fits = {("wnba", "Points"): {"c": 1.21, "n": 400, "ci90": (1.1, 1.33),
                                 "iterations": 3},
            ("wnba", "Rebounds"): {"c": 1.05, "n": 80, "ci90": (0.9, 1.2),
                                   "iterations": 2, "provisional": True}}
    md = render_report(fits, {("wnba", "Points"): {"n": 50, "log_loss": 0.61}},
                       {("wnba", "Points"): {"n": 50, "log_loss": 0.58}},
                       {"player_missing": 3}, ("2026-07-01", "2026-07-14"))
    assert '"wnba": {' in md                   # league-scoped paste-ready literal
    assert '"Points": 1.21,' in md             # trusted prop's fitted c
    assert "provisional" in md.lower()         # gated values clearly marked
    assert "0.58" in md and "0.61" in md       # old-vs-new validation visible
