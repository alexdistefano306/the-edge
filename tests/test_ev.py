from edge.ev import devig_pair, consensus, ev_rows, ev_envelope, match_failure
from edge.clv import pick_key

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
    # A gap beyond the discrepancy sigma cap (6.5 -> 15.5 is >3 sigma for a
    # c=1.0 strikeouts stat) is genuinely unpriceable -> informational row.
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(line=15.5)], market)
    assert unmatched == 0                            # matched a player, not a line
    r = rows[0]
    assert r["line_match"] is False and r["book_line"] == 6.5
    assert r["market_edge"] is None and r["consensus_p"] is None
    assert "line_gap" not in r


def test_ev_rows_wide_gap_surfaces_as_discrepancy_tier():
    # A wide-but-in-cap gap (6.5 -> 12.5, ~2.35 sigma) used to fall through as a
    # no-edge informational row; it now surfaces as a distinct, VISIBLE discrepancy
    # tier: a shrunk edge plus the raw gap, held to the higher line-gap bar.
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows([_dfs(line=12.5)], market)
    assert unmatched == 0
    r = rows[0]
    assert r["line_gap"] is True and r["discrepancy"] is True
    assert r["market_edge"] is not None and r["side"] == "under"
    assert r["gap"] == 6.0 and r["gap_sigma"] == 2.35
    assert r["translation"] == "one-point-normal"   # base method, no '-discrepancy' suffix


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
    rows, unmatched = ev_rows([_dfs(), _dfs(line=12.5)], market)
    env = ev_envelope(rows, unmatched, {"dk": {"ok": True, "props": 2}}, "2026-07-06T22:00:00Z")
    assert env["generated_at"] == "2026-07-06T22:00:00Z"
    assert env["unmatched_count"] == 0
    assert env["props"][0]["line_match"] is True     # edged rows sort before informational
    assert env["sources"]["dk"]["ok"] is True


def test_envelope_is_schema_v3():
    env = ev_envelope([], 0, {}, "2026-07-06T22:00:00Z")
    assert env["schema_version"] == 3


# --- one-sided price usage (measured overround, gating, flag propagation) ---

def _two_sided(book, player, line=5.5, over=-110, under=-110, prop="Strikeouts"):
    return {"book": book, "player": player, "prop_type": prop, "line": line,
            "over_american": over, "under_american": under}


def test_consensus_measures_book_overround_for_one_sided():
    # 5 two-sided pinnacle rows (>= MIN_TWO_SIDED) establish its measured overround,
    # then an over-only row for a line no book prices two-sided devigs against it.
    rows = [_two_sided("pinnacle", f"P{i}") for i in range(5)]
    rows.append({"book": "pinnacle", "player": "Solo Over", "prop_type": "Strikeouts",
                 "line": 4.5, "over_american": -110, "under_american": None})
    entry = consensus(rows)[("solo over|strikeouts", 4.5)]
    assert entry["one_sided"] is True
    # -110 implies .52381; measured overround (from -110/-110 rows) = 1.04762 -> p_over = .5
    assert abs(entry["p_over"] - 0.5) < 1e-4


def test_consensus_one_sided_uses_default_overround_when_sample_thin():
    # Only 2 two-sided rows for this book (< MIN_TWO_SIDED) -> DEFAULT_OVERROUND = 1.05.
    rows = [_two_sided("fanduel", "A"), _two_sided("fanduel", "B"),
            {"book": "fanduel", "player": "Solo", "prop_type": "Strikeouts", "line": 3.5,
             "over_american": -110, "under_american": None}]
    entry = consensus(rows)[("solo|strikeouts", 3.5)]
    assert entry["one_sided"] is True
    assert abs(entry["p_over"] - (0.523810 / 1.05)) < 1e-4


def test_consensus_one_sided_dropped_when_any_book_prices_two_sided():
    # Gating: an over-only estimate never enters a (key, line) a book already prices
    # two-sided — the real devigged price wins and the estimate is discarded.
    rows = [
        {"book": "pinnacle", "player": "Dup", "prop_type": "Strikeouts", "line": 6.5,
         "over_american": -120, "under_american": -105},
        {"book": "fanduel", "player": "Dup", "prop_type": "Strikeouts", "line": 6.5,
         "over_american": -140, "under_american": None},
    ]
    entry = consensus(rows)[("dup|strikeouts", 6.5)]
    assert "one_sided" not in entry
    assert entry["books"] == ["pinnacle"]
    assert abs(entry["p_over"] - devig_pair(-120, -105)) < 1e-9


def test_ev_rows_propagates_one_sided_flag():
    rows_in = [_two_sided("pinnacle", f"P{i}") for i in range(5)]
    rows_in.append({"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts",
                    "line": 6.5, "over_american": -130, "under_american": None})
    market = consensus(rows_in)
    r = ev_rows([_dfs()], market)[0][0]              # exact 6.5 match on the one-sided entry
    assert r["line_match"] is True
    assert r["one_sided"] is True


# --- line-gap translation rows ---

WNBA_BOOKS = [
    {"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points", "line": 25.5,
     "over_american": -125, "under_american": -102},
]


def _pp(player, prop_type, line):
    return {"player": player, "prop_type": prop_type, "line": line,
            "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}}


def test_ev_rows_line_gap_translates_big_over_edge():
    market = consensus(WNBA_BOOKS)
    rows, unmatched = ev_rows([_pp("A'ja Wilson", "Points", 20.5)], market)
    assert unmatched == 0
    r = rows[0]
    assert r["line_match"] is False and r["line_gap"] is True
    assert r["translation"] == "one-point-normal"
    assert r["book_line"] == 25.5 and r["side"] == "over"
    assert r["books"] == ["pinnacle"]
    assert r["consensus_p"] > 0.70                   # 20.5 is a big Over vs a 25.5 line
    assert r["market_edge"] > 0.15                   # huge edge vs the .5493 PP breakeven


def test_ev_rows_line_gap_prices_with_league_threaded():
    # A league-tagged WNBA line-gap: ev threads the row's league into
    # translate_p_over, so the 'wnba' Points c (1.683) is used. Pricing must be
    # byte-identical to the untagged path (which resolves the same c) -> Feed 2
    # unperturbed, now league-scoped.
    market = consensus(WNBA_BOOKS)
    tagged = {**_pp("A'ja Wilson", "Points", 20.5), "league": "wnba"}
    r_tag = ev_rows([tagged], market)[0][0]
    r_untag = ev_rows([_pp("A'ja Wilson", "Points", 20.5)], market)[0][0]
    assert r_tag["line_gap"] is True and r_tag["translation"] == "one-point-normal"
    assert abs(r_tag["consensus_p"] - r_untag["consensus_p"]) < 1e-12


def test_ev_rows_never_translates_from_one_sided_consensus():
    # One-sided entries are too soft to also extrapolate across a gap -> informational.
    rows_in = [_two_sided("pinnacle", f"P{i}", prop="Points") for i in range(5)]
    rows_in.append({"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
                    "line": 25.5, "over_american": -120, "under_american": None})
    market = consensus(rows_in)
    r = ev_rows([_pp("A'ja Wilson", "Points", 24.5)], market)[0][0]
    assert r["line_match"] is False
    assert "line_gap" not in r and r["market_edge"] is None


def test_ev_rows_passes_league_tag_through():
    market = consensus(WNBA_BOOKS)
    prop = {**_pp("A'ja Wilson", "Points", 25.5), "league": "WNBA"}
    r = ev_rows([prop], market)[0][0]
    assert r["league"] == "WNBA"


def test_ev_rows_sort_orders_exact_then_gap_then_informational():
    market = consensus(BOOK_ROWS)                    # Gausman Strikeouts, two-sided 6.5
    rows, _ = ev_rows([_dfs(line=15.5), _dfs(line=7.0), _dfs(line=6.5)], market)
    assert rows[0]["line_match"] is True                                   # exact edge first
    assert rows[1].get("line_gap") is True and rows[1]["market_edge"] is not None  # gap next
    assert rows[2]["market_edge"] is None and "line_gap" not in rows[2]    # informational (beyond cap) last


def test_consensus_keep_by_book_records_per_book_probs():
    rows = [
        {"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5, "over_american": -150, "under_american": 120},
        {"book": "rebet", "player": "A", "prop_type": "Shots", "line": 1.5, "over_american": -140, "under_american": 110},
    ]
    m = consensus(rows, keep_by_book=True)
    entry = m[(pick_key("A", "Shots"), 1.5)]
    assert set(entry["by_book"]) == {"fliff", "rebet"}
    assert abs(sum(entry["by_book"].values()) / 2 - entry["p_over"]) < 1e-12


def test_consensus_default_output_has_no_by_book():
    rows = [{"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5,
             "over_american": -150, "under_american": 120}]
    m = consensus(rows)
    assert "by_book" not in m[(pick_key("A", "Shots"), 1.5)]


# --- tiered ev_rows: sharp -> anchor app -> soft consensus ---

from edge.ev import TIER_HIGHLIGHT


def _app_entry(by_book):
    ps = list(by_book.values())
    return {"p_over": sum(ps) / len(ps), "books": sorted(by_book), "by_book": by_book}


def _pp_prop(**kw):
    base = {"player": "A", "prop_type": "Shots", "line": 1.5,
            "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}}
    base.update(kw)
    return base


def test_soft_tier_excludes_target_and_tags_tier():
    key = (pick_key("A", "Shots"), 1.5)
    soft = {key: _app_entry({"fliff": 0.62, "rebet": 0.60, "onyxodds": 0.58})}
    prop = {"player": "A", "prop_type": "Shots", "line": 1.5,
            "platforms": ["fliff"],
            "odds_by_platform": {"fliff": {"over": {"american": 120}, "under": {"american": -150}}}}
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        rows, unmatched = ev_rows([prop], {}, app_markets=[("soft", soft)])
    finally:
        apps.APPS.pop("fliff", None)
    assert unmatched == 0 and len(rows) == 1
    r = rows[0]
    assert r["anchor_tier"] == "soft"
    assert r["books"] == ["onyxodds", "rebet"]          # fliff's own price excluded
    assert abs(r["consensus_p"] - 0.59) < 1e-9          # (0.60+0.58)/2, over side
    assert r["side"] == "over"                          # +120 breakeven .4545 < .59


def test_soft_tier_yields_nothing_when_only_target_prices_it():
    key = (pick_key("A", "Shots"), 1.5)
    soft = {key: _app_entry({"fliff": 0.62, "rebet": 0.60})}
    prop = {"player": "A", "prop_type": "Shots", "line": 1.5, "platforms": ["fliff"],
            "odds_by_platform": {"fliff": {"over": {"american": 120}, "under": {"american": -150}}}}
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        rows, unmatched = ev_rows([prop], {}, app_markets=[("soft", soft)])
    finally:
        apps.APPS.pop("fliff", None)
    assert rows == [] and unmatched == 1                # exclusion left 1 book < SOFT_MIN_BOOKS


def test_anchor_tier_used_only_when_sharp_has_no_data_for_key():
    sharp_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Shots", "line": 1.5,
                   "over_american": -120, "under_american": 100}]
    market = consensus(sharp_rows)
    key = (pick_key("A", "Shots"), 1.5)
    anchor = {key: _app_entry({"prophetx": 0.99})}      # would dominate if consulted
    rows, _ = ev_rows([_pp_prop()], market, app_markets=[("anchor_app", anchor)])
    assert "anchor_tier" not in rows[0]                 # sharp exact wins; no tier tag


def test_sharp_rows_never_gain_anchor_tier_field():
    sharp_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Shots", "line": 1.5,
                   "over_american": -120, "under_american": 100}]
    rows, _ = ev_rows([_pp_prop()], consensus(sharp_rows))
    assert "anchor_tier" not in rows[0]


def test_sportsbook_app_breakevens_use_its_own_prices():
    from edge.ev import _breakevens
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        bes = _breakevens({"platforms": ["fliff"],
                           "odds_by_platform": {"fliff": {"over": {"american": 120},
                                                          "under": {"american": -150}}}})
    finally:
        apps.APPS.pop("fliff", None)
    assert any(p == "fliff" and s == "over" and abs(b - 100.0 / 220.0) < 1e-12 for p, s, b in bes)
    assert any(p == "fliff" and s == "under" and abs(b - 150.0 / 250.0) < 1e-12 for p, s, b in bes)


def test_tier_highlight_floors():
    assert TIER_HIGHLIGHT == {"sharp": 0.03, "anchor_app": 0.04, "soft": 0.05}


# --- _breakevens: pickem payout path + anchor-role skip (Plan-2 Task 4) ---


def test_breakevens_pickem_kind_uses_base_decimal_and_multiplier():
    from edge.ev import _breakevens
    from edge.odds import dfs_breakeven
    import edge.apps as apps
    apps.APPS["boom"] = {"kind": "pickem", "role": "target", "enabled": True,
                         "local_only": True, "base_decimal": 1.87, "flat_multiplier": 2.0}
    try:
        bes = _breakevens({"platforms": ["boom"],
                           "odds_by_platform": {"boom": {"over": {"multiplier": 1.5},
                                                         "under": {}}}})
    finally:
        apps.APPS.pop("boom", None)
    # over: uses the per-pick multiplier 1.5; under: falls back to flat_multiplier 2.0
    assert any(p == "boom" and s == "over" and abs(b - dfs_breakeven(1.87, 1.5)) < 1e-12 for p, s, b in bes)
    assert any(p == "boom" and s == "under" and abs(b - dfs_breakeven(1.87, 2.0)) < 1e-12 for p, s, b in bes)


def test_breakevens_anchor_role_is_never_a_bet_target():
    from edge.ev import _breakevens
    import edge.apps as apps
    # Synthetic anchor-role platform (lowercase per the Task-3 key guard). Uses a
    # made-up key, NOT a real registered one like "prophetx", so the test never
    # shadows a permanent entry mid-run; the conftest autouse fixture restores APPS
    # regardless, so the finally pop is belt-and-suspenders.
    apps.APPS["testanchor"] = {"kind": "sportsbook", "role": "anchor", "enabled": True,
                               "local_only": False}
    try:
        bes = _breakevens({"platforms": ["testanchor"],
                           "odds_by_platform": {"testanchor": {"over": {"american": -150},
                                                               "under": {"american": 120}}}})
    finally:
        apps.APPS.pop("testanchor", None)
    assert all(p != "testanchor" for p, _s, _b in bes)   # anchor emits NO breakeven


def test_consensus_prob_rows_contribute_like_a_sharp_book():
    book = [{"book": "pinnacle", "player": "A", "prop_type": "Points", "line": 24.5,
             "over_american": -110, "under_american": -110}]
    prob = [{"book": "kalshi", "player": "A", "prop_type": "Points", "line": 24.5,
             "p_over": 0.60}]
    m = consensus(book, prob_rows=prob)
    entry = m[(pick_key("A", "Points"), 24.5)]
    # pinnacle devig ~0.50 averaged with kalshi 0.60 -> ~0.55; kalshi in books
    assert 0.53 < entry["p_over"] < 0.57
    assert "kalshi" in entry["books"]


def test_consensus_prob_rows_none_is_byte_identical():
    book = [{"book": "pinnacle", "player": "A", "prop_type": "Points", "line": 24.5,
             "over_american": -120, "under_american": 100}]
    # consensus keys are (pick_key, line) tuples (not JSON-serializable), so the
    # byte-identical guarantee is asserted as direct dict equality of the two outputs.
    assert consensus(book) == consensus(book, prob_rows=None)


def test_consensus_prob_row_alone_creates_entry():
    prob = [{"book": "kalshi", "player": "B", "prop_type": "Rebounds", "line": 7.5,
             "p_over": 0.42}]
    m = consensus([], prob_rows=prob)
    assert m[(pick_key("B", "Rebounds"), 7.5)]["p_over"] == 0.42
