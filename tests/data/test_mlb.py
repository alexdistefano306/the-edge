import math

from edge.data.mlb import (
    parse_schedule_probables,
    aggregate_pitcher_gamelog,
    aggregate_hitter_gamelog,
    extract_boxscore_stat,
    find_game_pk,
)

SCHEDULE_JSON = {
    "dates": [{"games": [{
        "gamePk": 745001,
        "venue": {"name": "Fenway Park"},
        "teams": {
            "home": {"team": {"name": "Boston Red Sox"},
                     "probablePitcher": {"id": 657277, "fullName": "Tanner Houck"}},
            "away": {"team": {"name": "New York Yankees"},
                     "probablePitcher": {"id": 543037, "fullName": "Gerrit Cole"}},
        },
    }]}]
}

PITCHER_LOG_JSON = {"stats": [{"splits": [
    {"stat": {"strikeOuts": 8, "battersFaced": 25, "inningsPitched": "6.0", "numberOfPitches": 95}},
    {"stat": {"strikeOuts": 6, "battersFaced": 23, "inningsPitched": "5.2", "numberOfPitches": 88}},
]}]}

HITTER_LOG_JSON = {"stats": [{"splits": [
    {"stat": {"hits": 2, "atBats": 4, "plateAppearances": 4, "totalBases": 3}},
    {"stat": {"hits": 1, "atBats": 3, "plateAppearances": 4, "totalBases": 1}},
]}]}

BOXSCORE_JSON = {"teams": {
    "home": {"players": {"ID657277": {"stats": {"pitching": {"strikeOuts": 7}}}}},
    "away": {"players": {"ID592450": {"stats": {"batting": {"hits": 2}}}}},
}}

# A two-way player whose 'hits' key exists in BOTH groups (hits allowed vs hits got)
TWOWAY_BOX = {"teams": {"home": {"players": {"ID660271": {"stats": {
    "pitching": {"hits": 5},
    "batting": {"hits": 2},
}}}}}}


def test_parse_schedule_extracts_games_and_probables():
    games = parse_schedule_probables(SCHEDULE_JSON)
    assert games[0]["game_pk"] == 745001
    assert games[0]["venue"] == "Fenway Park"
    assert games[0]["home_pitcher"]["id"] == 657277
    assert games[0]["away_pitcher"]["fullName"] == "Gerrit Cole"


def test_aggregate_pitcher_kpct():
    agg = aggregate_pitcher_gamelog(PITCHER_LOG_JSON)
    # total K=14, total BF=48 -> 0.2917
    assert math.isclose(agg["k_pct"], 14 / 48, rel_tol=1e-6)
    assert agg["games"] == 2


def test_aggregate_pitcher_avg_ip():
    agg = aggregate_pitcher_gamelog(PITCHER_LOG_JSON)
    # IP '6.0' and '5.2' -> (6.0 + 5.667) / 2 = 5.833
    assert math.isclose(agg["avg_ip"], (6.0 + (5 + 2 / 3)) / 2, rel_tol=1e-6)


def test_aggregate_hitter_per_pa_rates():
    agg = aggregate_hitter_gamelog(HITTER_LOG_JSON)
    # hits=3, PA=8 -> 0.375 hits/PA
    assert math.isclose(agg["hits_per_pa"], 3 / 8, rel_tol=1e-6)
    assert agg["pa"] == 8


from edge.data.mlb import _reversed_gamelog


def test_reversed_gamelog_reverses_splits_newest_first():
    data = {"stats": [{"splits": [{"date": "2026-06-01"}, {"date": "2026-05-01"}]}]}
    out = _reversed_gamelog(data)
    assert [s["date"] for s in out["stats"][0]["splits"]] == ["2026-05-01", "2026-06-01"]


def test_reversed_gamelog_tolerates_empty_stats_list():
    # StatsAPI returns "stats": [] for a player with no games this season (e.g. injured
    # all year) — must not IndexError on the write-back.
    assert _reversed_gamelog({"stats": []}) == {"stats": [{"splits": []}]}


def test_reversed_gamelog_tolerates_missing_stats_key():
    assert _reversed_gamelog({}) == {"stats": [{"splits": []}]}


PITCHER_LOG_STARTS = {"stats": [{"splits": [
    {"stat": {"strikeOuts": 7, "battersFaced": 24, "inningsPitched": "6.0", "gamesStarted": 1}},
    {"stat": {"strikeOuts": 2, "battersFaced": 6, "inningsPitched": "1.1", "gamesStarted": 0}},
    {"stat": {"strikeOuts": 8, "battersFaced": 25, "inningsPitched": "5.2", "gamesStarted": 1}},
]}]}


def test_aggregate_pitcher_starts_vs_naive_ip():
    agg = aggregate_pitcher_gamelog(PITCHER_LOG_STARTS)
    assert agg["starts"] == 2
    assert agg["bf"] == 55
    # starts-only IP ignores the 1.1 relief outing: (6.0 + 5.667) / 2 = 5.833
    assert math.isclose(agg["avg_ip_starts"], (6.0 + (5 + 2 / 3)) / 2, rel_tol=1e-6)
    # naive avg drags it down with the relief game: (6 + 1.333 + 5.667) / 3 = 4.333
    assert math.isclose(agg["avg_ip"], (6.0 + (1 + 1 / 3) + (5 + 2 / 3)) / 3, rel_tol=1e-6)


def test_extract_boxscore_pitching_stat():
    assert extract_boxscore_stat(BOXSCORE_JSON, 657277, "strikeOuts") == 7


def test_extract_boxscore_missing_returns_none():
    assert extract_boxscore_stat(BOXSCORE_JSON, 999999, "strikeOuts") is None


def test_find_game_pk_matches_team():
    games = parse_schedule_probables(SCHEDULE_JSON)
    assert find_game_pk(games, "Boston Red Sox") == 745001
    assert find_game_pk(games, "New York Yankees") == 745001


def test_find_game_pk_no_match_returns_none():
    games = parse_schedule_probables(SCHEDULE_JSON)
    assert find_game_pk(games, "Chicago Cubs") is None


def test_extract_boxscore_respects_group_for_two_way_player():
    # hitter prop must read batting, not the first-found pitching value
    assert extract_boxscore_stat(TWOWAY_BOX, 660271, "hits", group="batting") == 2
    assert extract_boxscore_stat(TWOWAY_BOX, 660271, "hits", group="pitching") == 5
    # default (no group) keeps legacy pitching-first behavior
    assert extract_boxscore_stat(TWOWAY_BOX, 660271, "hits") == 5


def test_find_game_pk_exact_match_preferred_over_loose():
    games = [
        {"home_team": "New York Yankees", "away_team": "Boston Red Sox", "game_pk": 1},
        {"home_team": "New York Mets", "away_team": "Atlanta Braves", "game_pk": 2},
    ]
    # "New York Yankees" is exact -> game 1, not a loose match on "New York"
    assert find_game_pk(games, "New York Yankees") == 1
    # ambiguous substring ("New York" matches both) -> None, no silent wrong game
    assert find_game_pk(games, "New York") is None


from edge.data.mlb import recent_form, splits_summary

# newest-first gamelog splits with date/opponent/isHome, like fetch_*_gamelog returns
FORM_SPLITS = [
    {"date": "2026-06-20", "isHome": True,  "opponent": {"name": "Boston Red Sox"}, "stat": {"hits": 3, "totalBases": 4, "strikeOuts": 1, "plateAppearances": 5}},
    {"date": "2026-06-19", "isHome": True,  "opponent": {"name": "Boston Red Sox"}, "stat": {"hits": 2, "totalBases": 2, "strikeOuts": 0, "plateAppearances": 4}},
    {"date": "2026-06-18", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 0, "totalBases": 0, "strikeOuts": 2, "plateAppearances": 4}},
    {"date": "2026-06-17", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 1, "totalBases": 1, "strikeOuts": 1, "plateAppearances": 3}},
    {"date": "2026-06-16", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 2, "totalBases": 5, "strikeOuts": 0, "plateAppearances": 4}},
    {"date": "2026-06-15", "isHome": True,  "opponent": {"name": "Toronto Blue Jays"}, "stat": {"hits": 1, "totalBases": 1, "strikeOuts": 1, "plateAppearances": 4}},
]


def test_recent_form_games_and_over_rate():
    rf = recent_form(FORM_SPLITS, "hits", line=1.5, last_n=5)
    assert rf["sample"] == 5
    assert len(rf["games"]) == 5
    # newest first; values 3,2,0,1,2 vs 1.5 -> over,over,under,under,over
    assert [g["value"] for g in rf["games"]] == [3, 2, 0, 1, 2]
    assert [g["over"] for g in rf["games"]] == [True, True, False, False, True]
    assert rf["over_count"] == 3
    assert abs(rf["over_rate_vs_current_line"] - 0.6) < 1e-9


def test_recent_form_labels_home_and_away():
    rf = recent_form(FORM_SPLITS, "hits", line=1.5, last_n=3)
    assert rf["games"][0]["opp"] == "Boston Red Sox"      # isHome True -> no @
    assert rf["games"][2]["opp"] == "@Tampa Bay Rays"     # away -> @


def test_recent_form_empty_is_safe():
    rf = recent_form([], "hits", line=1.5)
    assert rf["sample"] == 0
    assert rf["over_rate_vs_current_line"] is None
    assert rf["games"] == []


def test_splits_summary_home_away_averages():
    sp = splits_summary(FORM_SPLITS, "hits")
    # home games: 2026-06-20 (3), 06-19 (2), 06-15 (1) -> avg 2.0 over 3
    assert sp["home"]["games"] == 3
    assert abs(sp["home"]["avg"] - 2.0) < 1e-9
    # away games: 06-18 (0), 06-17 (1), 06-16 (2) -> avg 1.0 over 3
    assert sp["away"]["games"] == 3
    assert abs(sp["away"]["avg"] - 1.0) < 1e-9


def test_splits_summary_empty_is_safe():
    sp = splits_summary([], "hits")
    assert sp["home"] == {"games": 0, "avg": 0.0}
    assert sp["away"] == {"games": 0, "avg": 0.0}


from edge.data.mlb import parse_team_hitting, parse_pitcher_season_baa, parse_game_weather

TEAM_HITTING = {"stats": [{"splits": [{"stat": {"strikeOuts": 1188, "plateAppearances": 5400, "obp": ".318"}}]}]}
PITCHER_SEASON = {"stats": [{"splits": [{"stat": {"avg": ".231", "era": "3.10"}}]}]}
GAME_FEED = {"gameData": {"weather": {"condition": "Clear", "temp": "74", "wind": "8 mph, Out To RF"}}}


def test_parse_team_hitting_k_pct_and_obp():
    t = parse_team_hitting(TEAM_HITTING)
    assert math.isclose(t["k_pct"], 1188 / 5400, rel_tol=1e-9)  # = 0.22
    assert math.isclose(t["obp"], 0.318, rel_tol=1e-9)


def test_parse_team_hitting_empty_safe():
    assert parse_team_hitting({"stats": [{"splits": []}]}) == {}


def test_parse_pitcher_season_baa():
    assert parse_pitcher_season_baa(PITCHER_SEASON) == 0.231
    assert parse_pitcher_season_baa({"stats": [{"splits": []}]}) is None


def test_parse_game_weather():
    w = parse_game_weather(GAME_FEED)
    assert w["condition"] == "Clear"
    assert w["temp_f"] == 74
    assert w["wind"] == "8 mph, Out To RF"
    assert parse_game_weather({}) == {}


from edge.data.mlb import parse_person_hand, parse_platoon_splits


def test_parse_person_hand_reads_pitch_and_bat_sides():
    j = {"people": [{"pitchHand": {"code": "L"}, "batSide": {"code": "R"}}]}
    assert parse_person_hand(j) == {"pitch": "L", "bat": "R"}


def test_parse_person_hand_tolerates_missing():
    assert parse_person_hand({"people": [{}]}) == {"pitch": None, "bat": None}
    assert parse_person_hand({}) == {"pitch": None, "bat": None}


def _platoon_payload(code_key="split"):
    def entry(code, stat):
        e = {"stat": stat}
        if code_key == "split":
            e["split"] = {"code": code}
        else:
            e["sitCode"] = code
        return e
    return {"stats": [{"splits": [
        entry("vl", {"plateAppearances": 120, "hits": 36, "totalBases": 60}),
        entry("vr", {"plateAppearances": 300, "hits": 66, "totalBases": 105}),
    ]}]}


def test_parse_platoon_splits_hitting_rates():
    out = parse_platoon_splits(_platoon_payload())
    assert out["vl"] == {"pa": 120, "hits_per_pa": 0.3, "tb_per_pa": 0.5}
    assert out["vr"]["pa"] == 300
    assert abs(out["vr"]["hits_per_pa"] - 0.22) < 1e-9


def test_parse_platoon_splits_tolerates_sitcode_key_style():
    out = parse_platoon_splits(_platoon_payload(code_key="sitCode"))
    assert out["vl"]["pa"] == 120


def test_parse_platoon_splits_pitching_group():
    j = {"stats": [{"splits": [
        {"split": {"code": "vl"}, "stat": {"battersFaced": 200, "strikeOuts": 50}},
    ]}]}
    out = parse_platoon_splits(j, group="pitching")
    assert out["vl"] == {"bf": 200, "k_pct": 0.25}
    assert "vr" not in out


from edge.data.mlb import parse_lineup_slots, parse_lineup_sides, parse_team_relief

BOX = {"teams": {
    "home": {"team": {"name": "Detroit Tigers"}, "battingOrder": [111, 222, 333]},
    "away": {"team": {"name": "Cleveland Guardians"}, "battingOrder": [444, 555]},
}}


def test_parse_lineup_slots_maps_pid_to_slot():
    slots = parse_lineup_slots(BOX)
    assert slots[111] == 1 and slots[333] == 3 and slots[444] == 1


def test_parse_lineup_slots_empty_before_lineups_post():
    assert parse_lineup_slots({"teams": {"home": {"battingOrder": []}, "away": {}}}) == {}


def test_parse_lineup_sides_keyed_by_team_name():
    sides = parse_lineup_sides(BOX)
    assert sides["detroit tigers"] == [111, 222, 333]
    assert sides["cleveland guardians"] == [444, 555]


def test_parse_team_relief_reads_rp_split():
    j = {"stats": [{"splits": [
        {"split": {"code": "rp"}, "stat": {"battersFaced": 2000, "strikeOuts": 520,
                                           "era": "3.98", "inningsPitched": "450.1"}},
    ]}]}
    out = parse_team_relief(j)
    assert abs(out["k_pct"] - 0.26) < 1e-9
    assert out["era"] == 3.98
    assert abs(out["ip"] - 450.333) < 0.01


def test_parse_team_relief_empty_when_no_rp_split():
    assert parse_team_relief({"stats": [{"splits": []}]}) == {}


from edge.data.mlb import pitcher_workload, hitter_workload


def _g(date, **stat):
    return {"date": date, "stat": stat}


def test_pitcher_workload_days_rest_and_last_pitches():
    splits = [_g("2026-06-28", numberOfPitches=104), _g("2026-06-22", numberOfPitches=88)]
    out = pitcher_workload(splits, "2026-07-03")
    assert out == {"days_rest": 5, "last_pitch_count": 104}


def test_pitcher_workload_none_when_no_dated_games():
    assert pitcher_workload([], "2026-07-03") == {"days_rest": None, "last_pitch_count": None}
    assert pitcher_workload([{"stat": {}}], "2026-07-03")["days_rest"] is None


def test_hitter_workload_counts_last_7_days():
    splits = [_g("2026-07-02"), _g("2026-07-01"), _g("2026-06-29"), _g("2026-06-20")]
    assert hitter_workload(splits, "2026-07-03") == {"games_last_7": 3}


def test_hitter_workload_none_on_bad_today():
    assert hitter_workload([_g("2026-07-02")], "junk") == {"games_last_7": None}


from edge.data.mlb import parse_live_state

GUMBO = {"gamePk": 777, "gameData": {"status": {"abstractGameState": "Live"}},
 "liveData": {
   "linescore": {"currentInning": 6, "inningHalf": "Bottom", "outs": 2},
   "plays": {"currentPlay": {"matchup": {
       "batter": {"id": 2, "fullName": "Riley Greene"},
       "pitcher": {"id": 1, "fullName": "Kevin Gausman"}}}},
   "boxscore": {"teams": {
     "away": {"players": {"ID1": {"person": {"fullName": "Kevin Gausman"},
                                  "stats": {"pitching": {"strikeOuts": 7, "numberOfPitches": 82}}}}},
     "home": {"players": {"ID2": {"person": {"fullName": "Riley Greene"},
                                  "stats": {"batting": {"hits": 2, "totalBases": 5}}}}},
   }},
 }}


def test_parse_live_state_reads_situation_and_matchup():
    s = parse_live_state(GUMBO)
    assert s["game_pk"] == 777 and s["abstract_state"] == "Live"
    assert (s["inning"], s["half"], s["outs"]) == (6, "Bottom", 2)
    assert s["batter"] == "Riley Greene" and s["pitcher"] == "Kevin Gausman"
    assert s["pitcher_pitch_count"] == 82


def test_parse_live_state_player_stats_keyed_by_lower_name():
    stats = parse_live_state(GUMBO)["player_stats"]
    assert stats["kevin gausman"]["strikeOuts"] == 7
    assert stats["riley greene"]["hits"] == 2
    assert stats["riley greene"]["totalBases"] == 5


def test_parse_live_state_tolerates_empty():
    s = parse_live_state({})
    assert s["player_stats"] == {} and s["inning"] is None


from edge.data.mlb import parse_boxscore_stats

# NOTE: named BOXSCORE_STATS_JSON, not BOX -- `BOX` is already a module-level
# fixture above (lineup-slot tests) and a same-name reassignment here would
# silently overwrite it, breaking test_parse_lineup_slots_maps_pid_to_slot /
# test_parse_lineup_sides_keyed_by_team_name (module globals execute top-to-bottom).
BOXSCORE_STATS_JSON = {"teams": {
    "away": {"players": {"ID1": {"person": {"fullName": "Kevin Gausman"},
                                 "stats": {"pitching": {"strikeOuts": 8, "numberOfPitches": 95},
                                           "batting": {"strikeOuts": 2, "hits": 0, "totalBases": 0}}}}},
    "home": {"players": {"ID2": {"person": {"fullName": "Riley Greene"},
                                 "stats": {"batting": {"hits": 3, "totalBases": 7}}}}},
}}


def test_parse_boxscore_stats_name_keyed_pitching_beats_batting_for_ks():
    s = parse_boxscore_stats(BOXSCORE_STATS_JSON)
    assert s["kevin gausman"]["strikeOuts"] == 8      # pitching line, not his batting Ks
    assert s["riley greene"] == {"strikeOuts": 0, "hits": 3, "totalBases": 7}


def test_parse_boxscore_stats_tolerates_empty():
    assert parse_boxscore_stats({}) == {}


from edge.data.mlb import parse_inning_runs_allowed, feed_abstract_state

# GUMBO-shaped feed: pitcher A (id 100) starts; pitcher B (id 200) relieves
# mid-inning-1. Runs are attributed by details.responsiblePitcher (the CHARGED
# pitcher), which after a handoff differs from matchup.pitcher.
INNING_FEED = {"gameData": {"status": {"abstractGameState": "Final"}}, "liveData": {"plays": {"allPlays": [
    # (a) inning 1, A on the mound, run charged to A
    {"about": {"inning": 1}, "matchup": {"pitcher": {"id": 100}},
     "runners": [{"details": {"isScoringEvent": True, "earned": True,
                              "responsiblePitcher": {"id": 100}}}]},
    # (b) inning 1, B now on the mound, but the run is CHARGED to A (inherited
    # runner) -> must count for A, not B
    {"about": {"inning": 1}, "matchup": {"pitcher": {"id": 200}},
     "runners": [{"details": {"isScoringEvent": True, "earned": True,
                              "responsiblePitcher": {"id": 100}}}]},
    # (c) inning 1, an UNEARNED run charged to A -> still counts (no earned filter)
    {"about": {"inning": 1}, "matchup": {"pitcher": {"id": 100}},
     "runners": [{"details": {"isScoringEvent": True, "earned": False,
                              "responsiblePitcher": {"id": 100}}}]},
    # (d) inning 1, malformed entries -> contribute nothing (non-dict runner, no
    # details, no responsiblePitcher, non-scoring)
    {"about": {"inning": 1}, "matchup": {"pitcher": {"id": 100}},
     "runners": ["garbage", {}, {"details": {}},
                 {"details": {"isScoringEvent": True}},
                 {"details": {"isScoringEvent": False,
                              "responsiblePitcher": {"id": 100}}}]},
    # (e) inning 2, run charged to A -> excluded from the inning-1 count, included
    # in the all-innings total
    {"about": {"inning": 2}, "matchup": {"pitcher": {"id": 100}},
     "runners": [{"details": {"isScoringEvent": True, "earned": True,
                              "responsiblePitcher": {"id": 100}}}]},
    "not-a-dict-play",
]}}}


def test_parse_inning_runs_allowed_counts_first_inning_charged():
    # (a)+(b)+(c) = 3 runs charged to A in inning 1; malformed (d) adds nothing.
    assert parse_inning_runs_allowed(INNING_FEED, 100, inning=1) == 3


def test_parse_inning_runs_allowed_handoff_counts_for_responsible_pitcher():
    # The inning-1 run in play (b) is charged to A while B was on the mound ->
    # B gets 0, A gets it.
    assert parse_inning_runs_allowed(INNING_FEED, 200, inning=1) == 0


def test_parse_inning_runs_allowed_unearned_counts():
    # Isolate the unearned play (c): a single earned=False scoring event still counts.
    feed = {"liveData": {"plays": {"allPlays": [
        {"about": {"inning": 1}, "runners": [{"details": {
            "isScoringEvent": True, "earned": False,
            "responsiblePitcher": {"id": 100}}}]},
    ]}}}
    assert parse_inning_runs_allowed(feed, 100, inning=1) == 1


def test_parse_inning_runs_allowed_all_innings_total_for_integrity_guard():
    # inning=None sums every inning: 3 (inning 1) + 1 (inning 2) = 4 for A.
    assert parse_inning_runs_allowed(INNING_FEED, 100, inning=None) == 4


def test_parse_inning_runs_allowed_tolerates_empty_and_malformed():
    assert parse_inning_runs_allowed({}, 100) == 0
    assert parse_inning_runs_allowed({"liveData": {"plays": {"allPlays": []}}}, 100) == 0


def test_parse_inning_runs_allowed_dedupes_runner_segments_within_a_play():
    # runners[] is per-movement-segment and the same runner can appear in several
    # segments of one play (observed on real feeds). If a feed ever double-flags
    # isScoringEvent across a runner's segments, the DISTINCT-runner-id count
    # must still score him once — never twice.
    feed = {"liveData": {"plays": {"allPlays": [
        {"about": {"inning": 1}, "runners": [
            # same runner (id 555), two scoring-flagged segments charged to 100
            {"details": {"isScoringEvent": True, "runner": {"id": 555},
                         "responsiblePitcher": {"id": 100}}},
            {"details": {"isScoringEvent": True, "runner": {"id": 555},
                         "responsiblePitcher": {"id": 100}}},
            # a DIFFERENT runner scoring in the same play still adds one
            {"details": {"isScoringEvent": True, "runner": {"id": 556},
                         "responsiblePitcher": {"id": 100}}},
        ]},
    ]}}}
    assert parse_inning_runs_allowed(feed, 100, inning=1) == 2


def test_parse_inning_runs_allowed_idless_scoring_segments_count_per_segment():
    # A scoring segment missing details.runner.id can't be identity-matched, so
    # each id-less segment falls back to counting once (unique sentinel per
    # segment); the boxscore integrity guard catches any inflation downstream.
    feed = {"liveData": {"plays": {"allPlays": [
        {"about": {"inning": 1}, "runners": [
            {"details": {"isScoringEvent": True,
                         "responsiblePitcher": {"id": 100}}},
            {"details": {"isScoringEvent": True,
                         "responsiblePitcher": {"id": 100}}},
        ]},
    ]}}}
    assert parse_inning_runs_allowed(feed, 100, inning=1) == 2


def test_feed_abstract_state():
    assert feed_abstract_state(INNING_FEED) == "Final"
    assert feed_abstract_state({"gameData": {"status": {"abstractGameState": "Live"}}}) == "Live"
    assert feed_abstract_state({}) is None
