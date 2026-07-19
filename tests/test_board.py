import collections

from edge.board import slug, build_board_entry, build_board, board_envelope

PROP = {
    "player": "Aaron Judge", "player_id": 592450, "team": "New York Yankees",
    "opponent": "Boston Red Sox", "venue": "Fenway Park",
    "prop_type": "Hits", "line": 1.5, "platform": "Underdog",
}

ENRICHED = {
    "projection": {"mu": 1.84, "prob_over": 0.82, "variance_class": "stable"},
    "inputs": {"model": "hitter_per_pa", "per_pa_rate": 0.31, "expected_pa": 4.3,
               "park_factor": 1.0, "games_sampled": 14, "season": 2026},
    "recent_form": {"stat_key": "hits", "games": [], "sample": 0,
                    "over_count": 0, "over_rate_vs_current_line": None,
                    "l5_avg": 0.0, "l15_avg": 0.0},
    "splits": {"home": {"games": 0, "avg": 0.0}, "away": {"games": 0, "avg": 0.0}},
    "context": {"venue": "Fenway Park", "park_factor": 1.0},
    "data_gaps": [],
}


def test_slug_is_stable_and_kebab():
    assert slug(PROP) == "aaron-judge-hits-1.5-underdog"


def test_entry_projectable_carries_rating_and_inputs():
    e = build_board_entry(PROP, ENRICHED, rank=1, in_focus=True, prerank=0.32)
    assert e["id"] == "aaron-judge-hits-1.5-underdog"
    assert e["projectable"] is True
    assert e["in_focus"] is True
    assert e["rank"] == 1
    assert e["prerank_score"] == 0.32
    assert e["projection"]["lean"] == "OVER"   # prob_over 0.82 -> OVER
    assert e["inputs"]["model"] == "hitter_per_pa"
    assert e["line"] == 1.5
    assert e["book"] == "Underdog"
    # reserved slots present but empty until later phases
    assert e["opponent_context"] is None
    assert e["line_history"] == []


def test_entry_lean_thresholds():
    over = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.62, "variance_class": "stable"}})
    under = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.30, "variance_class": "stable"}})
    flat = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.52, "variance_class": "stable"}})
    assert over["projection"]["lean"] == "OVER"
    assert under["projection"]["lean"] == "UNDER"
    assert flat["projection"]["lean"] == "lean"


def test_entry_carries_league_from_prop():
    # league is threaded from the prop (populated by scan's per-league loop) onto
    # every board entry — projectable and skipped alike.
    proj = build_board_entry({**PROP, "league": "mlb"}, ENRICHED)
    assert proj["league"] == "mlb"
    skipped = build_board_entry({**PROP, "league": "mlb"}, {"skip_reason": "not_projectable"})
    assert skipped["league"] == "mlb"
    # absent league (e.g. a prop from a path that never set it) is carried as None
    assert build_board_entry(PROP, ENRICHED)["league"] is None


def test_entry_skip_reason_when_not_projectable():
    e = build_board_entry(PROP, {"skip_reason": "player_id_unresolved"})
    assert e["projectable"] is False
    assert e["projection"] is None
    assert e["inputs"] is None
    assert e["skip_reason"] == "player_id_unresolved"
    assert e["id"] == "aaron-judge-hits-1.5-underdog"


BOARD_PROPS = [
    {"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "PP"},
    {"player": "B", "prop_type": "Hits", "line": 1.5, "platform": "UD"},
    {"player": "Z", "prop_type": "Hits", "line": 0.5, "platform": "UD"},  # not projectable
]

_E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
ENRICH_MAP = {
    "A": {**_E, "projection": {"mu": 8.0, "prob_over": 0.80, "variance_class": "stable"}},
    "B": {**_E, "projection": {"mu": 1.1, "prob_over": 0.58, "variance_class": "medium"}},
    "Z": {"skip_reason": "player_id_unresolved"},
}


def test_build_board_ranks_focus_and_keeps_unprojectable():
    entries = build_board(BOARD_PROPS, lambda p: ENRICH_MAP[p["player"]], top_n=1)
    by_player = {e["player"]: e for e in entries}
    # all three props are present (full board, nothing dropped)
    assert set(by_player) == {"A", "B", "Z"}
    # A has the bigger stable edge -> rank 1, in focus; B rank 2, not in focus (top_n=1)
    assert by_player["A"]["rank"] == 1 and by_player["A"]["in_focus"] is True
    assert by_player["B"]["rank"] == 2 and by_player["B"]["in_focus"] is False
    # Z kept but unprojectable, no rank
    assert by_player["Z"]["projectable"] is False and by_player["Z"]["rank"] is None
    # ranked entries come before unprojectable ones
    assert [e["player"] for e in entries] == ["A", "B", "Z"]


def test_board_envelope_wraps_entries_with_metadata():
    entries = [{"id": "x"}]
    env = board_envelope(entries, source_counts={"prizepicks": 5, "underdog": 7, "merged_deduped": 12},
                          season=2026, generated_at="2026-06-22T23:25:00Z")
    assert env["schema_version"] == 2
    assert env["generated_at"] == "2026-06-22T23:25:00Z"
    assert env["season"] == 2026
    assert env["source_counts"]["merged_deduped"] == 12
    assert env["props"] == entries


def _mk_enrich(probs):
    """enrich stub: per-player prob_over + variance_class."""
    def enrich(prop):
        prob, var = probs[prop["player"]]
        return {"projection": {"mu": 1.0, "prob_over": prob, "variance_class": var},
                "inputs": {}, "recent_form": None, "splits": None,
                "opponent_context": None, "conditions": None, "data_gaps": []}
    return enrich


def _pp_prop(player):
    return {"player": player, "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
            "platforms": ["PrizePicks"], "team": "DET"}


def test_ranking_clamps_extreme_probs_and_discounts_volatility():
    # A: extreme + volatile (classic model error profile). B: moderate + stable.
    # Unclamped edge ranking would put A first; clamped(0.70) x 0.7 weight ranks B first.
    probs = {"A": (0.95, "volatile"), "B": (0.68, "stable")}
    entries = build_board([_pp_prop("A"), _pp_prop("B")], _mk_enrich(probs), top_n=1)
    by_player = {e["player"]: e for e in entries}
    assert by_player["B"]["rank"] == 1 and by_player["B"]["in_focus"]
    assert by_player["A"]["rank"] == 2 and not by_player["A"]["in_focus"]
    # displayed edge still reflects the TRUE prob, not the clamped one
    assert by_player["A"]["edge"]["my_p"] == 0.95


import pytest
from edge.board import edge_block


def test_edge_block_underdog_over_uses_higher_side():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"over": {"american": -157, "multiplier": 0.82},
                     "under": {"american": 115, "multiplier": 1.03}}}
    eb = edge_block(prop, 0.62)            # prob_over .62 -> OVER, my_p = .62
    assert eb["side"] == "over"
    assert eb["my_p"] == 0.62
    assert eb["best"]["platform"] == "Underdog"
    assert eb["best"]["breakeven"] == pytest.approx(0.6519, abs=1e-3)   # 1/(1.8708*0.82)
    assert eb["best"]["edge"] == pytest.approx(-0.0319, abs=1e-3)


def test_edge_block_prizepicks_is_flat():
    prop = {"player": "x", "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks", "odds": None}
    eb = edge_block(prop, 0.62)
    assert eb["best"]["platform"] == "PrizePicks"
    assert eb["best"]["breakeven"] == pytest.approx(0.5493, abs=1e-3)
    assert eb["best"]["edge"] == pytest.approx(0.0707, abs=1e-3)


def test_edge_block_picks_best_platform_across_books():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5,
            "platforms": ["PrizePicks", "Underdog"],
            "odds_by_platform": {"PrizePicks": None,
                                 "Underdog": {"over": {"american": -112, "multiplier": 1.0}}}}
    eb = edge_block(prop, 0.62)            # UD over 1.0x -> .5345 (edge .0855) beats PP .5493
    assert eb["best"]["platform"] == "Underdog"
    assert eb["best"]["edge"] == pytest.approx(0.0855, abs=1e-3)
    assert set(eb["by_platform"]) == {"PrizePicks", "Underdog"}


def test_edge_block_under_uses_under_side_and_complement():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"over": {"american": -300, "multiplier": 0.6},
                     "under": {"american": 200, "multiplier": 1.5}}}
    eb = edge_block(prop, 0.30)            # prob_over .30 -> UNDER, my_p = .70
    assert eb["side"] == "under"
    assert eb["my_p"] == 0.70
    assert eb["best"]["breakeven"] == pytest.approx(0.3564, abs=1e-3)   # 1/(1.8708*1.5)
    assert eb["best"]["edge"] == pytest.approx(0.3436, abs=1e-3)


def test_edge_block_none_when_leaned_side_unpriced():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"under": {"american": 115, "multiplier": 1.03}}}   # only under priced
    eb = edge_block(prop, 0.62)            # leans OVER but no over odds
    assert eb["best"] is None
    assert eb["by_platform"] == {}


def test_edge_block_carries_real_underdog_odds_and_source():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"over": {"american": -157, "multiplier": 0.82}}}
    eb = edge_block(prop, 0.62)
    assert eb["best"]["source"] == "underdog_real"
    assert eb["best"]["american"] == -157
    assert eb["best"]["multiplier"] == 0.82


def test_edge_block_prizepicks_source_has_no_american():
    prop = {"player": "x", "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks", "odds": None}
    eb = edge_block(prop, 0.62)
    assert eb["best"]["source"] == "prizepicks_assumed"
    assert eb["best"]["american"] is None
    assert eb["best"]["multiplier"] == 1.0


def test_entry_carries_edge_block():
    edge = {"my_p": 0.82, "side": "over",
            "best": {"platform": "Underdog", "breakeven": 0.55, "edge": 0.27},
            "by_platform": {"Underdog": {"breakeven": 0.55, "edge": 0.27}}}
    e = build_board_entry(PROP, ENRICHED, rank=1, in_focus=True, prerank=0.1, edge=edge)
    assert e["edge"]["best"]["edge"] == 0.27


def test_unprojectable_entry_has_null_edge():
    e = build_board_entry(PROP, {"skip_reason": "player_id_unresolved"})
    assert e["edge"] is None


def test_build_board_ranks_by_best_edge():
    props = [
        {"player": "Lo", "prop_type": "Hits", "line": 1.5,
         "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}},
        {"player": "Hi", "prop_type": "Hits", "line": 1.5,
         "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}},
    ]
    E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
    em = {"Lo": {**E, "projection": {"mu": 1, "prob_over": 0.58, "variance_class": "stable"}},
          "Hi": {**E, "projection": {"mu": 1, "prob_over": 0.70, "variance_class": "stable"}}}
    entries = build_board(props, lambda p: em[p["player"]], top_n=1)
    bp = {e["player"]: e for e in entries}
    # both PP-flat (0.5493); Hi has the bigger edge -> rank 1, in focus
    assert bp["Hi"]["rank"] == 1 and bp["Hi"]["in_focus"] is True
    assert bp["Lo"]["rank"] == 2 and bp["Lo"]["in_focus"] is False
    assert bp["Hi"]["edge"]["best"]["edge"] == pytest.approx(0.1507, abs=1e-3)


def test_board_entry_carries_matchup():
    enriched = {"projection": {"mu": 1.0, "prob_over": 0.6, "variance_class": "medium"},
                "inputs": {}, "recent_form": None, "splits": None,
                "opponent_context": None, "conditions": None, "data_gaps": [],
                "matchup": {"lineup": {"slot": 3, "posted": True}}}
    entry = build_board_entry({"player": "A", "prop_type": "Hits", "line": 1.5,
                               "platform": "PrizePicks"}, enriched)
    assert entry["matchup"] == {"lineup": {"slot": 3, "posted": True}}


def test_skipped_entry_matchup_none():
    entry = build_board_entry({"player": "A", "prop_type": "Hits", "line": 1.5,
                               "platform": "PrizePicks"}, {"skip_reason": "not_projectable"})
    assert entry["matchup"] is None


def test_cal_edge_present_and_differs_from_raw_when_cal_p_differs():
    # A projectable, priced prop whose enrich carries prob_over AND a different cal_p.
    # cal_edge is edge_block(prop, cal_p) (unclamped) and must differ from the raw
    # edge (edge_block(prop, prob_over)) it is displayed alongside.
    prop = {"player": "Cal", "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
            "platforms": ["PrizePicks"], "team": "DET"}
    enrich = lambda p: {**_E, "projection": {"mu": 1.0, "prob_over": 0.70, "cal_p": 0.58,
                                             "variance_class": "stable"}}
    entry = build_board([prop], enrich, top_n=1)[0]
    assert entry["cal_edge"] is not None
    assert entry["cal_edge"]["best"]["edge"] == edge_block(prop, 0.58)["best"]["edge"]
    assert entry["cal_edge"]["best"]["edge"] != entry["edge"]["best"]["edge"]
    # raw edge still reflects the raw prob_over (unchanged display statement)
    assert entry["edge"]["best"]["edge"] == edge_block(prop, 0.70)["best"]["edge"]


def test_cal_edge_none_when_cal_p_absent():
    prop = {"player": "NoCal", "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
            "platforms": ["PrizePicks"], "team": "DET"}
    enrich = lambda p: {**_E, "projection": {"mu": 1.0, "prob_over": 0.70,
                                             "variance_class": "stable"}}  # no cal_p
    entry = build_board([prop], enrich, top_n=1)[0]
    assert entry["cal_edge"] is None


def test_unprojectable_entry_has_null_cal_edge():
    e = build_board_entry(PROP, {"skip_reason": "player_id_unresolved"})
    assert e["cal_edge"] is None


def test_ranking_prefers_cal_p_when_present():
    # raw prob says extreme (0.95) but cal_p says coin flip -> a modest cal_p prop outranks it
    def mk(player, prob, cal):
        return {"player": player, "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
                "platforms": ["PrizePicks"], "team": "DET",
                "_proj": {"mu": 1.0, "prob_over": prob, "cal_p": cal, "variance_class": "stable"}}
    def enrich(prop):
        return {"projection": dict(prop["_proj"]), "inputs": {}, "recent_form": None,
                "splits": None, "opponent_context": None, "conditions": None,
                "data_gaps": [], "matchup": None}
    entries = build_board([mk("A", 0.95, 0.51), mk("B", 0.62, 0.62)], enrich, top_n=1)
    by = {e["player"]: e for e in entries}
    assert by["B"]["rank"] == 1 and by["B"]["in_focus"]
    assert by["A"]["edge"]["my_p"] == 0.95          # displayed edge still raw


# ---- registry bet-target apps price the leaned side (focus-area ingestion) ----


def test_edge_block_sportsbook_app_prices_leaned_side():
    prop = {"player": "x", "prop_type": "Points", "line": 18.5, "platform": "parlayplay",
            "odds": {"over": {"american": -110, "multiplier": None},
                     "under": {"american": -120, "multiplier": None}}}
    eb = edge_block(prop, 0.62)            # leans OVER
    assert eb["best"]["platform"] == "parlayplay"
    assert eb["best"]["source"] == "parlayplay_real"
    assert eb["best"]["breakeven"] == pytest.approx(110.0 / 210.0, abs=1e-4)
    assert eb["best"]["edge"] == pytest.approx(0.62 - 110.0 / 210.0, abs=1e-3)
    assert eb["best"]["american"] == -110
    assert eb["best"]["multiplier"] is None


def test_edge_block_app_with_best_price_wins_best_across_books():
    prop = {"player": "x", "prop_type": "Points", "line": 18.5,
            "platforms": ["PrizePicks", "parlayplay"],
            "odds_by_platform": {
                "PrizePicks": None,   # flat 0.5493
                "parlayplay": {"over": {"american": -102, "multiplier": None},
                               "under": {"american": -125, "multiplier": None}}}}
    eb = edge_block(prop, 0.62)
    # parlayplay -102 -> 0.5050 breakeven beats PP's flat 0.5493
    assert eb["best"]["platform"] == "parlayplay"
    assert set(eb["by_platform"]) == {"PrizePicks", "parlayplay"}
    assert eb["by_platform"]["PrizePicks"]["edge"] < eb["by_platform"]["parlayplay"]["edge"]


def test_edge_block_app_one_sided_leaned_side_unpriced_is_skipped():
    prop = {"player": "x", "prop_type": "Points", "line": 18.5, "platform": "rebet",
            "odds": {"over": {"american": None, "multiplier": None},
                     "under": {"american": -130, "multiplier": None}}}
    eb = edge_block(prop, 0.62)            # leans OVER; rebet only priced the under
    assert eb["best"] is None
    assert eb["by_platform"] == {}


def test_edge_block_anchor_role_app_is_never_a_bet_target(monkeypatch):
    import edge.board as board
    monkeypatch.setitem(board.APPS, "fakeexchange",
                        {"kind": "sportsbook", "role": "anchor", "enabled": True})
    prop = {"player": "x", "prop_type": "Points", "line": 18.5, "platform": "fakeexchange",
            "odds": {"over": {"american": -105, "multiplier": None}}}
    eb = edge_block(prop, 0.62)
    assert eb["best"] is None              # anchors are probability sources only


def test_edge_block_pickem_app_uses_registry_payout_shape(monkeypatch):
    import edge.board as board
    monkeypatch.setitem(board.APPS, "fakepickem",
                        {"kind": "pickem", "role": "target", "enabled": True,
                         "base_decimal": 1.8, "flat_multiplier": 1.0})
    prop = {"player": "x", "prop_type": "Points", "line": 18.5, "platform": "fakepickem",
            "odds": None}
    eb = edge_block(prop, 0.62)
    assert eb["best"]["source"] == "fakepickem_real"
    assert eb["best"]["breakeven"] == pytest.approx(1.0 / 1.8, abs=1e-4)


def test_build_board_app_best_price_can_put_prop_in_focus():
    """The point of the feature: at the SAME model probability, the prop carrying
    a sharper app price out-ranks the PP-flat one and takes the focus slot."""
    props = [
        {"player": "PPOnly", "prop_type": "Points", "line": 18.5,
         "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}},
        {"player": "AppPriced", "prop_type": "Points", "line": 18.5,
         "platforms": ["PrizePicks", "parlayplay"],
         "odds_by_platform": {
             "PrizePicks": None,
             "parlayplay": {"over": {"american": 105, "multiplier": None},
                            "under": {"american": -135, "multiplier": None}}}},
    ]
    E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
    em = {p["player"]: {**E, "projection": {"mu": 20, "prob_over": 0.62,
                                            "variance_class": "stable"}} for p in props}
    entries = build_board(props, lambda p: em[p["player"]], top_n=1)
    bp = {e["player"]: e for e in entries}
    assert bp["AppPriced"]["rank"] == 1 and bp["AppPriced"]["in_focus"] is True
    assert bp["AppPriced"]["edge"]["best"]["platform"] == "parlayplay"
    assert bp["PPOnly"]["rank"] == 2 and bp["PPOnly"]["in_focus"] is False


# ---- diversity-aware focus selection (fix low-line / one-player domination) ---

def _diverse_enrich(prob=0.66):
    E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
    return lambda p: {**E, "projection": {"mu": 10, "prob_over": prob,
                                          "variance_class": "stable"}}


def _priced(player, prop_type, line, platform="parlayplay", american=120):
    return {"player": player, "prop_type": prop_type, "line": line,
            "platforms": [platform],
            "odds_by_platform": {platform: {"over": {"american": american, "multiplier": None},
                                            "under": {"american": -150, "multiplier": None}}}}


def test_focus_caps_one_pick_per_player_by_default():
    # one star with 6 correlated props + 5 other players with 1 each
    props = [_priced("Star", pt, 10.5) for pt in
             ("Points", "Rebounds", "Assists", "Pts+Rebs", "Pts+Asts", "Rebs+Asts")]
    props += [_priced(f"P{i}", "Points", 12.5) for i in range(5)]
    entries = build_board(props, _diverse_enrich(), top_n=6)
    focus = [e for e in entries if e["in_focus"]]
    players = collections.Counter(e["player"] for e in focus)
    assert len(focus) == 6
    assert players["Star"] == 1              # 6 correlated Star legs collapse to her best one
    assert len(players) == 6                 # six distinct players


def test_focus_prop_type_cap_forces_variety():
    # 12 Total Bases hitters + 4 Strikeouts pitchers; cap must let pitchers in
    props = [_priced(f"H{i}", "Total Bases", 1.5) for i in range(12)]
    props += [_priced(f"P{i}", "Strikeouts", 6.5, platform="Underdog", american=-115) for i in range(4)]
    entries = build_board(props, _diverse_enrich(), top_n=9)   # cap = max(3, ceil(9/3)) = 3
    focus = [e for e in entries if e["in_focus"]]
    types = collections.Counter(e["prop_type"] for e in focus)
    assert types["Strikeouts"] >= 1          # variety cap frees slots for the other type
    assert types["Total Bases"] <= 6         # not the entire board


def test_focus_fill_relaxes_caps_rather_than_underfill():
    # only Total Bases available and all one player-per: fill must still reach top_n
    props = [_priced(f"H{i}", "Total Bases", 1.5) for i in range(20)]
    entries = build_board(props, _diverse_enrich(), top_n=15)
    focus = [e for e in entries if e["in_focus"]]
    assert len(focus) == 15                  # under-filling is worse than exceeding the type cap
    assert len({e["player"] for e in focus}) == 15   # still 1 per player


def test_focus_selection_keeps_score_order_ranking():
    # in_focus never reorders the board; rank still strictly by score
    props = [_priced(f"P{i}", "Points", 12.5) for i in range(5)]
    entries = [e for e in build_board(props, _diverse_enrich(), top_n=3) if e["projectable"]]
    ranks = [e["rank"] for e in entries]
    assert ranks == sorted(ranks)            # 1..N in order
    assert [e["in_focus"] for e in entries][:3] == [True, True, True]


def test_focus_per_player_can_be_relaxed_explicitly():
    props = [_priced("Star", pt, 10.5) for pt in ("Points", "Rebounds", "Assists")]
    entries = build_board(props, _diverse_enrich(), top_n=3, per_player=99, prop_type_cap=99)
    focus = [e for e in entries if e["in_focus"]]
    assert sum(1 for e in focus if e["player"] == "Star") == 3   # opt back into concentration
