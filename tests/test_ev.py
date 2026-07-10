from edge.ev import devig_pair, consensus, ev_rows, ev_envelope, match_failure

BOOK_ROWS = [
    {"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5,
     "over_american": -130, "under_american": 100},
    {"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5,
     "over_american": -120, "under_american": -105},
]


def test_devig_pair_strips_vig_multiplicatively():
    # -130 implies .565217, +100 implies .5; devigged P(over) = .565217/1.065217
    assert abs(devig_pair(-130, 100) - 0.530612) < 1e-4


def test_devig_pair_none_when_one_sided():
    assert devig_pair(-130, None) is None
    assert devig_pair(None, 100) is None


def test_consensus_averages_books_at_same_line():
    m = consensus(BOOK_ROWS)
    entry = m[("kevin gausman|strikeouts", 6.5)]
    dk = 0.530612
    pin = (120/220) / ((120/220) + (105/205))   # devig(-120, -105)
    assert abs(entry["p_over"] - (dk + pin) / 2) < 1e-4
    assert sorted(entry["books"]) == ["dk", "pinnacle"]


def _dfs(platform="Underdog", line=6.5, odds=None):
    if odds is None and platform == "Underdog":
        odds = {"over": {"american": -137, "multiplier": 1.0},
                "under": {"american": -122, "multiplier": 1.0}}
    return {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": line,
            "platforms": [platform], "odds_by_platform": {platform: odds}}


def test_ev_rows_exact_match_computes_best_side_edge():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs()], market)
    assert unmatched == 0
    r = rows[0]
    assert r["line_match"] is True
    assert r["side"] == "over"                       # consensus p_over > .5
    # UD 1.0x multiplier -> breakeven = 1/UD_BASE = .534522
    assert abs(r["dfs_breakeven"] - 0.534522) < 1e-4
    assert abs(r["market_edge"] - (r["consensus_p"] - r["dfs_breakeven"])) < 1e-9
    assert r["books"] == sorted(r["books"])


def test_ev_rows_prizepicks_flat_breakeven():
    market = consensus(BOOK_ROWS)
    rows, _ = ev_rows([_dfs(platform="PrizePicks", odds=None)], market)
    # PP flat: breakeven = 1/PP_BASE = .549280
    assert abs(rows[0]["dfs_breakeven"] - 0.549280) < 1e-4


def test_ev_rows_line_mismatch_is_informational():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(line=7.0)], market)
    assert unmatched == 0                            # matched a player, not a line
    r = rows[0]
    assert r["line_match"] is False and r["book_line"] == 6.5
    assert r["market_edge"] is None and r["consensus_p"] is None


def test_ev_rows_counts_unmatched_players():
    rows, unmatched = ev_rows(
        [{"player": "Nobody", "prop_type": "Hits", "line": 1.5,
          "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}}],
        consensus(BOOK_ROWS))
    assert rows == [] and unmatched == 1


def test_match_failure_flags_zero_join_only_when_both_sides_have_data():
    market = consensus(BOOK_ROWS)
    assert match_failure([], market, [_dfs()]) is True    # data on both sides, no join = bug
    assert match_failure([], {}, [_dfs()]) is False       # books degraded, not a key bug
    assert match_failure([], market, []) is False         # no DFS side, nothing to join
    rows, _ = ev_rows([_dfs()], market)
    assert match_failure(rows, market, [_dfs()]) is False


def test_envelope_shape_and_sorting():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(), _dfs(line=7.0)], market)
    env = ev_envelope(rows, unmatched, {"dk": {"ok": True, "props": 2}}, "2026-07-06T22:00:00Z")
    assert env["generated_at"] == "2026-07-06T22:00:00Z"
    assert env["unmatched_count"] == 0
    assert env["props"][0]["line_match"] is True     # edged rows sort before informational
    assert env["sources"]["dk"]["ok"] is True
