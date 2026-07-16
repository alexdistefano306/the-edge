"""Tennis data-adapter tests (T4). Every parser + Elo + name-normalizer + the
grading resolver is PURE and exercised against hand-built fixtures matching the
recon-confirmed schemas (Sackmann mirror `atp_matches_YYYY.csv`, ESPN tennis
scoreboard, tennis-data.co.uk). NO live network is used anywhere here; the
`fetch_*` live functions are LOCAL-ONLY and never exercised (mirrors
tests/data/test_lol.py's posture).

Fixtures are inlined (hand-built dicts/CSV strings) rather than separate files:
the task scope is exactly three files, so no fixture files are created."""
import pytest

import edge.data.tennis as tennis
from edge.calib import REALIZED
from edge.data.tennis import (
    NOT_RESOLVED,
    EloModel,
    build_elo,
    explode_player_rows,
    names_match,
    normalize_name,
    parse_scoreboard,
    parse_sackmann_csv,
    parse_tennis_data_csv,
    realized_for_date,
    resolve_opponent,
    rolling_rates,
    serve_rates,
    split_linescore,
)


# ---------------------------------------------------------------------------
# Sackmann-mirror fixtures (recon §3c CONFIRMED columns)
# ---------------------------------------------------------------------------

# Three Alcaraz matches: two completed (Hard), one RET (Hard) so the retirement
# exclusion is isolated to the score flag, not the surface gate. Plus a loser
# mirror for each. Only the columns the adapter uses are populated (a real pull
# has ~49 columns; the parser tolerates extras / missing extras).
_SACKMANN_ATP = (
    "tourney_date,surface,round,best_of,minutes,score,"
    "winner_name,loser_name,winner_hand,loser_hand,winner_rank,loser_rank,"
    "w_ace,w_df,w_svpt,w_1stIn,w_1stWon,w_2ndWon,w_SvGms,w_bpSaved,w_bpFaced,"
    "l_ace,l_df,l_svpt,l_1stIn,l_1stWon,l_2ndWon,l_SvGms,l_bpSaved,l_bpFaced\n"
    # Match 1 -- completed, Hard, 2026-07-10
    "20260710,Hard,F,3,130,6-4 3-6 7-5,"
    "Carlos Alcaraz,Jannik Sinner,R,R,1,2,"
    "8,2,90,55,45,20,14,3,5,"
    "6,4,95,58,42,18,14,4,7\n"
    # Match 2 -- RETIREMENT, Hard, 2026-07-03 (must be excluded from rolling/Elo)
    "20260703,Hard,SF,3,45,6-2 3-0 RET,"
    "Carlos Alcaraz,Casper Ruud,R,R,1,8,"
    "100,100,100,100,100,100,100,100,100,"
    "100,100,100,100,100,100,100,100,100\n"
    # Match 3 -- completed, Hard, 2026-06-15
    "20260615,Hard,QF,3,110,7-6 6-4,"
    "Carlos Alcaraz,Alexander Zverev,R,R,1,3,"
    "5,3,60,38,30,12,10,2,3,"
    "7,5,66,40,33,14,10,3,6\n"
)

_SACKMANN_WTA = (
    "tourney_date,surface,round,best_of,minutes,score,"
    "winner_name,loser_name,winner_hand,loser_hand,winner_rank,loser_rank,"
    "w_ace,w_df,w_svpt,w_1stIn,w_1stWon,w_2ndWon,w_SvGms,w_bpSaved,w_bpFaced,"
    "l_ace,l_df,l_svpt,l_1stIn,l_1stWon,l_2ndWon,l_SvGms,l_bpSaved,l_bpFaced\n"
    "20260710,Hard,F,3,95,6-3 6-4,"
    "Aryna Sabalenka,Iga Swiatek,R,R,1,2,"
    "4,5,70,40,38,10,10,2,4,"
    "2,6,72,42,35,12,10,3,6\n"
)


def _atp_matches():
    return parse_sackmann_csv(_SACKMANN_ATP, "atp")


# ---- Sackmann parse + derived serve rates ---------------------------------


def test_parse_sackmann_normalizes_rows_and_flags_retirement():
    rows = _atp_matches()
    assert len(rows) == 3
    assert all(r["tour"] == "atp" for r in rows)
    m1 = next(r for r in rows if r["winner_name"] == "Carlos Alcaraz"
              and r["loser_name"] == "Jannik Sinner")
    assert m1["surface"] == "Hard"
    assert m1["best_of"] == 3
    assert m1["date"] == "2026-07-10"          # YYYYMMDD -> ISO
    assert m1["retirement"] is False
    assert m1["w_ace"] == 8 and m1["w_svpt"] == 90
    ret = next(r for r in rows if r["loser_name"] == "Casper Ruud")
    assert ret["retirement"] is True           # detected from "RET" in score


def test_parse_sackmann_distinguishes_gap_from_zero():
    # A blank serve column is a GAP (None), NOT a real 0 (cs2 hardening).
    text = (
        "tourney_date,surface,round,best_of,score,winner_name,loser_name,"
        "w_ace,w_df,w_svpt,l_ace,l_df,l_svpt\n"
        "20260101,Clay,R32,3,6-0 6-0,A B,C D,,0,80,3,1,70\n"
    )
    row = parse_sackmann_csv(text, "atp")[0]
    assert row["w_ace"] is None    # blank -> gap
    assert row["w_df"] == 0        # "0" -> real zero, preserved


def test_serve_rates_derived_from_confirmed_columns():
    m1 = next(r for r in _atp_matches() if r["loser_name"] == "Jannik Sinner")
    pr = next(p for p in explode_player_rows([m1]) if p["player"] == "Carlos Alcaraz")
    rates = serve_rates(pr)
    assert rates["serve_point_win"] == pytest.approx((45 + 20) / 90)
    assert rates["ace_rate"] == pytest.approx(8 / 90)
    assert rates["df_rate"] == pytest.approx(2 / 90)
    assert rates["first_in"] == pytest.approx(55 / 90)
    # hold = (SvGms - breaks_suffered)/SvGms; breaks_suffered = bpFaced - bpSaved
    assert rates["hold"] == pytest.approx((14 - (5 - 3)) / 14)
    # return_point_win = 1 - opponent's serve-point-win (same row's l_ cols)
    assert rates["return_point_win"] == pytest.approx(1 - (42 + 18) / 95)


def test_rolling_rates_pool_counts_and_exclude_retirement_row():
    rows = _atp_matches()
    alcaraz = [p for p in explode_player_rows(rows) if p["player"] == "Carlos Alcaraz"]
    # Surface Hard: matches 1 + 3 completed, match 2 is RET (same surface) ->
    # excluded. Pooled over RAW COUNTS, not a mean of ratios.
    r = rolling_rates(alcaraz, surface="Hard")
    assert r["n_matches"] == 2
    assert r["serve_point_win"] == pytest.approx((65 + 42) / (90 + 60))
    assert r["ace_rate"] == pytest.approx((8 + 5) / (90 + 60))
    # The retirement row's absurd stats (all 100) would blow the rate up if it
    # were included -- proof it was excluded.
    assert r["serve_point_win"] < 0.9


def test_atp_and_wta_kept_separate():
    atp = parse_sackmann_csv(_SACKMANN_ATP, "atp")
    wta = parse_sackmann_csv(_SACKMANN_WTA, "wta")
    assert all(r["tour"] == "atp" for r in atp)
    assert all(r["tour"] == "wta" for r in wta)
    # Same-named player would never pool across tours: the lists are disjoint
    # inputs and rolling_rates only sees what the caller passes it.
    sab = [p for p in explode_player_rows(wta) if p["player"] == "Aryna Sabalenka"]
    rr = rolling_rates(sab)
    assert rr["n_matches"] == 1
    assert rr["ace_rate"] == pytest.approx(4 / 70)


# ---------------------------------------------------------------------------
# Offline surface-blended Elo
# ---------------------------------------------------------------------------


def test_elo_known_sequence_yields_expected_ratings_and_win_prob():
    # A beats B once, both start 1500, K=32, E=0.5 -> A=1516, B=1484.
    rows = [{"winner_name": "A", "loser_name": "B", "surface": "Hard",
             "date": "2026-01-01", "retirement": False}]
    elo = build_elo(rows, k=32.0, surface_weight=0.5, base=1500.0)
    assert elo.rating("A") == pytest.approx(1516.0)
    assert elo.rating("B") == pytest.approx(1484.0)
    # P(A beats B) = 1/(1+10^((1484-1516)/400)) = 0.545922...
    assert elo.win_prob("A", "B") == pytest.approx(0.545922, abs=1e-5)
    assert elo.win_prob("B", "A") == pytest.approx(1 - 0.545922, abs=1e-5)


def test_elo_symmetric_unrated_is_half():
    elo = build_elo([], k=32.0)
    assert elo.win_prob("Nobody1", "Nobody2") == pytest.approx(0.5)


def test_elo_surface_blend_shifts_toward_specialist_surface():
    # A only ever wins on clay -> clay rating rises, hard stays at base, so the
    # blended rating is higher on clay than on hard.
    rows = [{"winner_name": "A", "loser_name": "B", "surface": "Clay",
             "date": "2026-01-01", "retirement": False}]
    elo = build_elo(rows, k=32.0, surface_weight=0.5, base=1500.0)
    clay = elo.rating("A", surface="Clay")
    hard = elo.rating("A", surface="Hard")
    overall = elo.rating("A")
    assert clay > hard
    # clay = 0.5*1516 + 0.5*1516 = 1516 ; hard = 0.5*1500 + 0.5*1516 = 1508
    assert clay == pytest.approx(1516.0)
    assert hard == pytest.approx(1508.0)
    assert overall == pytest.approx(1516.0)


def test_elo_skips_retirement_rows():
    rows = [{"winner_name": "A", "loser_name": "B", "surface": "Hard",
             "date": "2026-01-01", "retirement": True}]
    elo = build_elo(rows, k=32.0)
    assert elo.rating("A") == pytest.approx(1500.0)   # untouched


# ---------------------------------------------------------------------------
# ESPN scoreboard: linescore split + parse
# ---------------------------------------------------------------------------


def test_split_linescore_games_sets_and_tb_counts_as_game():
    r = split_linescore("6-4|3-6|7-5")
    assert r["sets"] == [(6, 4), (3, 6), (7, 5)]
    assert r["games_a"] == 6 + 3 + 7
    assert r["games_b"] == 4 + 6 + 5
    assert r["total_games"] == 31
    assert r["sets_a"] == 2 and r["sets_b"] == 1
    assert r["total_sets"] == 3


def test_split_linescore_7_6_set_credits_seven_games():
    r = split_linescore("7-6|6-7|6-4")
    # TB set counts as a game: winner of a 7-6 set gets 7, loser 6.
    assert r["sets"] == [(7, 6), (6, 7), (6, 4)]
    assert r["games_a"] == 7 + 6 + 6
    assert r["games_b"] == 6 + 7 + 4
    assert r["total_games"] == 36
    assert r["sets_a"] == 2 and r["sets_b"] == 1


def test_split_linescore_strips_tiebreak_point_parens():
    # ESPN/tennis-data sometimes render "7-6(5)"; the (5) is TB points, not games.
    r = split_linescore("7-6(5)|6-3")
    assert r["sets"] == [(7, 6), (6, 3)]
    assert r["total_games"] == 7 + 6 + 6 + 3


_ESPN_ATP = {
    "events": [
        {
            "id": "401",
            "date": "2026-07-11T00:30:00Z",   # 2026-07-10 20:30 EDT
            "competitions": [{
                "date": "2026-07-11T00:30:00Z",
                "surface": "Hard",
                "format": {"sets": {"count": 3}},
                "competitors": [
                    {"order": 1, "winner": True,
                     "athlete": {"displayName": "Carlos Alcaraz"},
                     "linescores": [{"value": 6}, {"value": 3}, {"value": 7}]},
                    {"order": 2, "winner": False,
                     "athlete": {"displayName": "Jannik Sinner"},
                     "linescores": [{"value": 4}, {"value": 6}, {"value": 5}]},
                ],
                "status": {"type": {"completed": True, "state": "post",
                                    "name": "STATUS_FINAL", "description": "Final"}},
            }],
        },
        {   # a second Alcaraz-surname player -> ambiguity source for resolution
            "id": "402",
            "date": "2026-07-11T02:00:00Z",
            "competitions": [{
                "date": "2026-07-11T02:00:00Z",
                "surface": "Hard",
                "format": {"sets": {"count": 3}},
                "competitors": [
                    {"order": 1, "winner": True,
                     "athlete": {"displayName": "Pablo Alcaraz"},
                     "linescores": [{"value": 6}, {"value": 4}]},
                    {"order": 2, "winner": False,
                     "athlete": {"displayName": "Taylor Fritz"},
                     "linescores": [{"value": 3}, {"value": 6}]},
                ],
                "status": {"type": {"completed": True, "name": "STATUS_FINAL",
                                    "description": "Final"}},
            }],
        },
        {   # retired
            "id": "403",
            "date": "2026-07-11T05:00:00Z",
            "competitions": [{
                "date": "2026-07-11T05:00:00Z",
                "competitors": [
                    {"order": 1, "winner": True,
                     "athlete": {"displayName": "Novak Djokovic"},
                     "linescores": [{"value": 6}, {"value": 3}]},
                    {"order": 2, "winner": False,
                     "athlete": {"displayName": "Daniil Medvedev"},
                     "linescores": [{"value": 2}, {"value": 0}]},
                ],
                "status": {"type": {"completed": True, "name": "STATUS_RETIRED",
                                    "description": "Retired"}},
            }],
        },
        {   # walkover
            "id": "404",
            "date": "2026-07-11T06:00:00Z",
            "competitions": [{
                "date": "2026-07-11T06:00:00Z",
                "competitors": [
                    {"order": 1, "athlete": {"displayName": "Holger Rune"}},
                    {"order": 2, "athlete": {"displayName": "Casper Ruud"}},
                ],
                "status": {"type": {"completed": True, "name": "STATUS_WALKOVER",
                                    "description": "Walkover"}},
            }],
        },
    ]
}

_ESPN_WTA = {
    "events": [{
        "id": "501",
        "date": "2026-07-10T15:00:00Z",
        "competitions": [{
            "date": "2026-07-10T15:00:00Z",
            "surface": "Hard",
            "format": {"sets": {"count": 3}},
            "competitors": [
                {"order": 1, "winner": True,
                 "athlete": {"displayName": "Aryna Sabalenka"},
                 "linescores": [{"value": 6}, {"value": 4}]},
                {"order": 2, "winner": False,
                 "athlete": {"displayName": "Iga Swiatek"},
                 "linescores": [{"value": 3}, {"value": 6}]},
            ],
            "status": {"type": {"completed": True, "name": "STATUS_FINAL",
                                "description": "Final"}},
        }],
    }]
}


def test_parse_scoreboard_extracts_players_games_sets_and_status():
    matches = parse_scoreboard(_ESPN_ATP, "atp")
    m = next(x for x in matches if x["player_a"] == "Carlos Alcaraz")
    assert m["player_b"] == "Jannik Sinner"
    assert m["tour"] == "atp"
    assert m["linescore"] == "6-4|3-6|7-5"
    assert m["games_a"] == 16 and m["games_b"] == 15
    assert m["total_games"] == 31
    assert m["sets_a"] == 2 and m["sets_b"] == 1 and m["total_sets"] == 3
    assert m["completed"] is True
    assert m["retired"] is False and m["walkover"] is False
    assert m["surface"] == "Hard"
    assert m["best_of"] == 3
    assert m["date"] == "2026-07-10"   # ET boundary, not naive UTC slice


def test_parse_scoreboard_flags_retired_and_walkover():
    matches = parse_scoreboard(_ESPN_ATP, "atp")
    ret = next(x for x in matches if x["player_a"] == "Novak Djokovic")
    assert ret["retired"] is True
    wo = next(x for x in matches if x["player_a"] == "Holger Rune")
    assert wo["walkover"] is True


# ---------------------------------------------------------------------------
# Name normalization + opponent resolution (M3 / GATE #8)
# ---------------------------------------------------------------------------


def test_name_normalization_matches_across_formats():
    assert names_match("Alcaraz C.", "Carlos Alcaraz")
    assert names_match("C. Alcaraz", "Carlos Alcaraz")
    assert names_match("Alcaraz", "Carlos Alcaraz")       # last-only, initial unknown
    assert names_match("Alcaraz C.", "Alcaraz")
    assert not names_match("Sinner J.", "Carlos Alcaraz")
    assert not names_match("Alcaraz P.", "Carlos Alcaraz")  # different initial


def test_name_normalization_strips_accents_and_handles_hyphen():
    assert names_match("Auger-Aliassime F.", "Felix Auger-Aliassime")
    assert names_match("Cirstea S.", "Sorana Cîrstea")     # accent-insensitive


def test_normalize_name_doubles_pair_is_none():
    assert normalize_name("Arevalo M / Pavic M") is None


def test_resolve_opponent_unique_match_returns_opponent_and_context():
    matches = parse_scoreboard(_ESPN_ATP, "atp") + parse_scoreboard(_ESPN_WTA, "wta")
    res = resolve_opponent("Carlos Alcaraz", matches)
    assert res is not NOT_RESOLVED
    assert res["opponent"] == "Jannik Sinner"
    assert res["tour"] == "atp"
    assert res["surface"] == "Hard"
    assert res["best_of"] == 3


def test_resolve_opponent_abbreviated_name_resolves():
    matches = parse_scoreboard(_ESPN_ATP, "atp") + parse_scoreboard(_ESPN_WTA, "wta")
    res = resolve_opponent("Alcaraz C.", matches)
    assert res is not NOT_RESOLVED
    assert res["opponent"] == "Jannik Sinner"


def test_resolve_opponent_searches_both_tours():
    matches = parse_scoreboard(_ESPN_ATP, "atp") + parse_scoreboard(_ESPN_WTA, "wta")
    res = resolve_opponent("Aryna Sabalenka", matches)
    assert res is not NOT_RESOLVED
    assert res["opponent"] == "Iga Swiatek"
    assert res["tour"] == "wta"


def test_resolve_opponent_ambiguous_returns_not_resolved():
    # Two "Alcaraz" last names (Carlos + Pablo); a bare "Alcaraz" is ambiguous.
    matches = parse_scoreboard(_ESPN_ATP, "atp")
    assert resolve_opponent("Alcaraz", matches) is NOT_RESOLVED


def test_resolve_opponent_absent_returns_not_resolved():
    matches = parse_scoreboard(_ESPN_ATP, "atp")
    assert resolve_opponent("Roger Federer", matches) is NOT_RESOLVED


def test_resolve_opponent_doubles_pair_returns_not_resolved():
    matches = parse_scoreboard(_ESPN_ATP, "atp")
    assert resolve_opponent("Arevalo M / Pavic M", matches) is NOT_RESOLVED


# ---------------------------------------------------------------------------
# tennis-data.co.uk parser
# ---------------------------------------------------------------------------

_TENNIS_DATA = (
    "Date,Tournament,Surface,Best of,Winner,Loser,Comment,"
    "W1,L1,W2,L2,W3,L3,W4,L4,W5,L5,Wsets,Lsets,"
    "PSW,PSL,B365W,B365L,MaxW,MaxL,AvgW,AvgL\n"
    "2026-07-10,Some Open,Hard,3,Alcaraz C.,Sinner J.,Completed,"
    "6,4,3,6,7,5,,,,,2,1,"
    "1.53,2.55,1.50,2.60,1.60,2.75,1.55,2.65\n"
    "2026-07-09,Some Open,Clay,3,Nadal R.,Thiem D.,Retired,"
    "6,2,3,0,,,,,,,1,0,"
    "1.20,4.50,1.22,4.20,1.25,4.80,1.23,4.40\n"
)


def test_parse_tennis_data_games_odds_and_comment():
    rows = parse_tennis_data_csv(_TENNIS_DATA)
    assert len(rows) == 2
    m = rows[0]
    assert m["winner"] == "Alcaraz C." and m["loser"] == "Sinner J."
    assert m["surface"] == "Hard" and m["best_of"] == 3
    assert m["comment"] == "Completed"
    assert m["retirement"] is False
    assert m["sets"] == [(6, 4), (3, 6), (7, 5)]
    assert m["w_sets"] == 2 and m["l_sets"] == 1
    assert m["psw"] == pytest.approx(1.53) and m["psl"] == pytest.approx(2.55)
    assert m["avgw"] == pytest.approx(1.55)


def test_parse_tennis_data_flags_retirement():
    rows = parse_tennis_data_csv(_TENNIS_DATA)
    ret = rows[1]
    assert ret["comment"] == "Retired"
    assert ret["retirement"] is True
    assert ret["sets"] == [(6, 2), (3, 0)]


# ---------------------------------------------------------------------------
# Grading resolution: realized_for_date + REALIZED['tennis'] (split cadence)
# ---------------------------------------------------------------------------


def test_realized_for_date_games_sets_same_day_and_serve_stats_lagged():
    espn = parse_scoreboard(_ESPN_ATP, "atp")
    sackmann = explode_player_rows(_atp_matches())
    out = realized_for_date("2026-07-10", espn_matches=espn,
                            sackmann_player_rows=sackmann)
    al = out["carlos alcaraz"]
    # Same-day games/sets from ESPN (6-4 3-6 7-5).
    assert al["games_won"] == 16
    assert al["total_games"] == 31
    assert al["sets_won"] == 2
    assert al["total_sets"] == 3
    # Lagged serve stats from the Sackmann mirror.
    assert al["aces"] == 8
    assert al["double_faults"] == 2
    # Break Points Won = breaks BY Alcaraz = opp_bpFaced - opp_bpSaved = 7 - 4.
    assert al["break_points_won"] == 3


def test_realized_for_date_et_boundary():
    espn = parse_scoreboard(_ESPN_ATP, "atp")
    # Alcaraz's match is 2026-07-11T00:30Z == 2026-07-10 20:30 EDT -> it lands
    # on the 07-10 ET date, NOT a naive 07-11 UTC-date slice.
    assert "carlos alcaraz" in realized_for_date("2026-07-10", espn_matches=espn)
    assert "carlos alcaraz" not in realized_for_date("2026-07-11", espn_matches=espn)


def test_realized_for_date_lagged_serve_stat_stays_none_not_zero():
    # Games/sets present same-day, but the mirror hasn't backfilled yet -> the
    # serve stats must be ABSENT (extractor -> None), never zero-filled.
    espn = parse_scoreboard(_ESPN_ATP, "atp")
    out = realized_for_date("2026-07-10", espn_matches=espn, sackmann_player_rows=None)
    al = out["carlos alcaraz"]
    assert REALIZED["tennis"]["Games Won"](al) == 16.0
    assert REALIZED["tennis"]["Aces"](al) is None
    assert REALIZED["tennis"]["Break Points Won"](al) is None


def test_realized_for_date_excludes_retirement_serve_rows():
    # A retired Sackmann row must not contribute serve stats (partial + biased).
    espn = parse_scoreboard(_ESPN_ATP, "atp")
    sackmann = explode_player_rows(_atp_matches())
    # Casper Ruud only appears in the RET match -> no serve stats graded for him.
    out = realized_for_date("2026-07-03", sackmann_player_rows=sackmann)
    assert "casper ruud" not in out and "carlos alcaraz" not in out


def test_realized_tennis_extractors_read_keys_and_none_on_missing():
    stats = {"games_won": 16, "total_games": 31, "sets_won": 2, "total_sets": 3,
             "aces": 8, "double_faults": 2, "break_points_won": 3}
    assert REALIZED["tennis"]["Total Games"](stats) == 31.0
    assert REALIZED["tennis"]["Games Won"](stats) == 16.0
    assert REALIZED["tennis"]["Total Sets"](stats) == 3.0
    assert REALIZED["tennis"]["Sets Won"](stats) == 2.0
    assert REALIZED["tennis"]["Aces"](stats) == 8.0
    assert REALIZED["tennis"]["Double Faults"](stats) == 2.0
    assert REALIZED["tennis"]["Break Points Won"](stats) == 3.0
    assert REALIZED["tennis"]["Aces"]({}) is None
    assert REALIZED["tennis"]["Total Games"]({}) is None


# ---------------------------------------------------------------------------
# Zero-network invariant: import + every parser touches no network
# ---------------------------------------------------------------------------


def test_import_and_parsers_make_zero_network_calls(monkeypatch):
    def _boom(*a, **k):
        raise AssertionError("network call attempted from a pure parser")

    # The single network chokepoint every fetch_* funnels through.
    monkeypatch.setattr(tennis, "_http_get", _boom)

    # Run every pure entry point -- none may hit the network.
    atp = parse_sackmann_csv(_SACKMANN_ATP, "atp")
    explode = explode_player_rows(atp)
    serve_rates(explode[0])
    rolling_rates(explode)
    build_elo(atp)
    split_linescore("6-4|3-6|7-5")
    espn = parse_scoreboard(_ESPN_ATP, "atp")
    resolve_opponent("Carlos Alcaraz", espn)
    normalize_name("Carlos Alcaraz")
    names_match("Alcaraz C.", "Carlos Alcaraz")
    parse_tennis_data_csv(_TENNIS_DATA)
    realized_for_date("2026-07-10", espn_matches=espn, sackmann_player_rows=explode)
    assert isinstance(build_elo(atp), EloModel)


# ---------------------------------------------------------------------------
# Audit fixes (post-T4 adversarial audit): completed-gate, retired marker,
# doubleheader abstain, accent-folded join keys, corroborated lag join,
# within-match resolution ambiguity, particle/translit names, Elo round order,
# per-rate effective counts.
# ---------------------------------------------------------------------------

from edge.data.tennis import join_key


def _espn(player_a, player_b, linescore, *, date="2026-07-10", tour="atp",
          completed=True, retired=False, walkover=False):
    parts = split_linescore(linescore)
    return {
        "tour": tour, "player_a": player_a, "player_b": player_b,
        "games_a": parts["games_a"], "games_b": parts["games_b"],
        "total_games": parts["total_games"],
        "sets_a": parts["sets_a"], "sets_b": parts["sets_b"],
        "total_sets": parts["total_sets"],
        "completed": completed, "retired": retired, "walkover": walkover,
        "surface": "Hard", "best_of": 3, "date": date,
    }


def _lag_row(player, opponent, *, date="2026-07-06", ace=5, df=2,
             opp_bpFaced=8, opp_bpSaved=5, retirement=False, tour="atp"):
    return {"player": player, "opponent": opponent, "tour": tour, "date": date,
            "retirement": retirement, "ace": ace, "df": df,
            "opp_bpFaced": opp_bpFaced, "opp_bpSaved": opp_bpSaved}


def test_realized_ignores_scheduled_and_in_progress_matches():
    # BLOCKER FIX: a scheduled event (no linescore) or an in-progress one must
    # contribute NOTHING -- previously they zero-filled games_won=0 / graded a
    # partial mid-match count.
    scheduled = _espn("A One", "B Two", "", completed=False)
    live = _espn("C Three", "D Four", "6-4|3-2", completed=False)
    out = realized_for_date("2026-07-10", espn_matches=[scheduled, live])
    assert out == {}


def test_realized_retired_match_emits_values_with_retired_marker():
    # The B1 line-aware Void rule needs the partial counts AND the signal.
    ret = _espn("A One", "B Two", "6-3|2-0", retired=True)
    out = realized_for_date("2026-07-10", espn_matches=[ret])
    rec = out[join_key("A One")]
    assert rec["total_games"] == 11
    assert rec["retired"] is True


def test_realized_doubleheader_same_date_abstains():
    # MAJOR FIX: two completed matches for one player on one ET date -- the
    # per-player output can't say which match a prop belongs to; drop-not-guess
    # (previously last-event-wins overwrote).
    m1 = _espn("A One", "B Two", "6-4|6-1")
    m2 = _espn("A One", "C Three", "3-6|4-6")
    out = realized_for_date("2026-07-10", espn_matches=[m1, m2])
    a_rec = out.get(join_key("A One"), {})
    assert "total_games" not in a_rec
    # The unambiguous opponents still grade off their single match each.
    assert out[join_key("B Two")]["total_games"] == 17
    assert out[join_key("C Three")]["total_games"] == 19


def test_realized_keys_are_accent_folded():
    # MAJOR FIX: ESPN accented display names must join a board row ASCII
    # spelling -- keys are join_key()-folded.
    m = _espn("Iga Świątek", "B Two", "6-4|6-1")
    out = realized_for_date("2026-07-10", espn_matches=[m])
    assert "iga swiatek" in out
    assert out["iga swiatek"]["games_won"] == 12


def test_lag_join_disambiguates_by_espn_opponent():
    # BLOCKER FIX: Sackmann rows share the tournament-level date, so a player
    # has colliding R32 and F rows; the same-day ESPN opponent is the witness
    # that picks the right one (previously last-row-wins graded a wrong round).
    espn = [_espn("Carlos Alcaraz", "Ben Shelton", "6-4|6-4", date="2026-07-10")]
    rows = [
        _lag_row("Carlos Alcaraz", "Quentin Halys", date="2026-07-06", ace=3),
        _lag_row("Carlos Alcaraz", "Ben Shelton", date="2026-07-06", ace=15),
    ]
    out = realized_for_date("2026-07-10", espn_matches=espn,
                            sackmann_player_rows=rows)
    assert out[join_key("Carlos Alcaraz")]["aces"] == 15


def test_lag_join_abstains_without_witness_when_ambiguous():
    rows = [
        _lag_row("Carlos Alcaraz", "Quentin Halys", date="2026-07-06", ace=3),
        _lag_row("Carlos Alcaraz", "Ben Shelton", date="2026-07-06", ace=15),
    ]
    out = realized_for_date("2026-07-10", sackmann_player_rows=rows)
    assert join_key("Carlos Alcaraz") not in out


def test_lag_join_day_two_plus_requires_witness():
    # A mid-tournament prop (date != tourney_date) joins ONLY via the witness.
    rows = [_lag_row("Carlos Alcaraz", "Ben Shelton", date="2026-07-06", ace=9)]
    out_blind = realized_for_date("2026-07-10", sackmann_player_rows=rows)
    assert join_key("Carlos Alcaraz") not in out_blind
    espn = [_espn("Carlos Alcaraz", "Ben Shelton", "6-4|6-4", date="2026-07-10")]
    out = realized_for_date("2026-07-10", espn_matches=espn,
                            sackmann_player_rows=rows)
    assert out[join_key("Carlos Alcaraz")]["aces"] == 9


def test_lag_join_unique_exact_date_row_still_grades_without_witness():
    rows = [_lag_row("Casper Ruud", "Holger Rune", date="2026-07-10", ace=4)]
    out = realized_for_date("2026-07-10", sackmann_player_rows=rows)
    assert out[join_key("Casper Ruud")]["aces"] == 4
    assert out[join_key("Casper Ruud")]["break_points_won"] == 3  # 8 - 5


def test_resolve_opponent_within_match_ambiguity_not_resolved():
    # BLOCKER FIX: both players of ONE match matching the board name (sibling
    # matchups) must be ambiguous -- the old elif resolved it, and could even
    # return the player as her own opponent.
    match = _espn("Karolina Pliskova", "Kristyna Pliskova", "6-4|6-4",
                  tour="wta")
    assert resolve_opponent("Pliskova K.", [match]) is NOT_RESOLVED
    assert resolve_opponent("Karolina Pliskova", [match]) is NOT_RESOLVED
    assert resolve_opponent("Pliskova", [match]) is NOT_RESOLVED


def test_normalize_name_particle_surnames_agree_across_formats():
    # MINOR FIX: particle surnames arrive with the particles in different
    # positions per format; the last-token surname key makes formats agree.
    assert names_match("Luca Van Assche", "Van Assche L.")
    assert names_match("Alex de Minaur", "de Minaur A.")
    assert names_match("Juan Martin del Potro", "Del Potro J.")
    assert names_match("Botic van de Zandschulp", "van de Zandschulp B.")


def test_normalize_name_translit_non_decomposable_letters():
    # MINOR FIX: NFKD can't fold stroke letters; the translit table must.
    assert names_match("Łukasz Kubot", "Lukasz Kubot")
    assert names_match("Laslo Đere", "Laslo Dere")
    assert join_key("Iga Świątek") == "iga swiatek"


def test_build_elo_orders_rounds_within_a_tournament():
    # MINOR FIX: tournament-level dates need the round column as the clock --
    # the final must apply AFTER the earlier rounds regardless of name order.
    rows = [
        {"winner_name": "Aaron", "loser_name": "Carl", "surface": "Hard",
         "date": "2026-07-06", "round": "F", "retirement": False},
        {"winner_name": "Zed", "loser_name": "Aaron", "surface": "Hard",
         "date": "2026-07-06", "round": "R32", "retirement": False},
    ]
    elo = build_elo(rows)
    # Hand-compute the correct (round-ordered) sequence: R32 first, then F.
    expected = EloModel()
    expected.update("Zed", "Aaron", "Hard")
    expected.update("Aaron", "Carl", "Hard")
    assert elo.overall == expected.overall


def test_rolling_rates_per_stat_effective_counts_and_no_zero_fill():
    # MINOR FIX: a row with svpt but a blank ace column must not enter the ace
    # denominator (implicit zero-fill), and the effective counts must reflect
    # rows that actually carried each stat.
    rows = []
    for i in range(8):   # 8 rows with NO serve stats at all
        rows.append({"date": "2026-06-%02d" % (10 + i), "surface": "Hard",
                     "retirement": False, "svpt": None})
    # 2 rows with full serve stats: 5 aces / 80 pts each
    for i in range(2):
        rows.append({"date": "2026-06-%02d" % (20 + i), "surface": "Hard",
                     "retirement": False, "svpt": 80, "ace": 5, "df": 2,
                     "1stIn": 50, "1stWon": 40, "2ndWon": 15})
    # 1 row with svpt present but ace ABSENT (mirror gap) -- must not dilute.
    rows.append({"date": "2026-06-25", "surface": "Hard", "retirement": False,
                 "svpt": 100, "ace": None, "df": None,
                 "1stIn": 60, "1stWon": 45, "2ndWon": 20})
    rates = rolling_rates(rows)
    assert rates["n_matches"] == 11
    assert rates["n_ace"] == 2
    assert rates["ace_rate"] == pytest.approx(10 / 160)   # NOT 10/260
    assert rates["n_serve"] == 3   # the ace-less row still carries serve pts
    assert rates["serve_point_win"] == pytest.approx((55 + 55 + 65) / 260)
