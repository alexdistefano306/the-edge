import edge.calib as calib
import edge.data.wnba as wnba_data
import edge.data.tennis as tennis_data
import edge.grade_run_cli as gr
from edge.grade_run import grade_pending
from edge.grading import VOID
from edge.grade_run_cli import (
    extract_value,
    fetch_actual,
    gradeable_prop_types,
    wnba_fetch_actual,
    wnba_gradeable_prop_types,
    tennis_fetch_actual,
    tennis_gradeable_prop_types,
)

BOX = {"teams": {"home": {"players": {"ID1": {"stats": {
    "batting": {"hits": 2, "runs": 1, "rbi": 3, "homeRuns": 1, "totalBases": 4},
    "pitching": {"strikeOuts": 7, "outs": 18, "baseOnBalls": 2},
}}}}}}


def test_pitcher_prop_reads_pitching_group():
    assert extract_value(BOX, 1, "Strikeouts") == 7
    assert extract_value(BOX, 1, "Pitching Outs") == 18


def test_hitter_prop_reads_batting_group():
    assert extract_value(BOX, 1, "Hits") == 2
    assert extract_value(BOX, 1, "Home Runs") == 1


def test_composite_sums_keys():
    assert extract_value(BOX, 1, "Hits+Runs+RBIs") == 2 + 1 + 3


def test_unmapped_prop_returns_none():
    assert extract_value(BOX, 1, "Saves") is None


def test_gradeable_covers_every_intake_prop():
    # No silent dead-zone: every MLB prop type intake accepts must be auto-gradeable.
    # VARIANCE is league-scoped (Task F3); gradeable_prop_types() is MLB-only today.
    from edge.intake import VARIANCE
    gradeable_lower = {p.lower() for p in gradeable_prop_types()}
    assert set(VARIANCE["mlb"]) <= gradeable_lower


# ---- Hitter Fantasy Score (weighted batting composite) ----------------------
# A full batting line exercising every weight. PrizePicks scoring chart
# (confirmed 2026-07-16): Single 3, Double 5, Triple 8, HR 10, Run 2, RBI 2,
# BB 2, HBP 2, SB 5. With hits=4 (1 single, 1 double, 1 triple, 1 HR), runs=2,
# rbi=3, BB=1, HBP=1, SB=2:
#   3(1B) + 5(2B) + 8(3B) + 10(HR) + 2*2(R) + 2*3(RBI) + 2(BB) + 2(HBP) + 5*2(SB)
#   = 3 + 5 + 8 + 10 + 4 + 6 + 2 + 2 + 10 = 50
BOX_FANTASY = {"teams": {"home": {"players": {"ID1": {"stats": {"batting": {
    "hits": 4, "doubles": 1, "triples": 1, "homeRuns": 1,
    "runs": 2, "rbi": 3, "baseOnBalls": 1, "hitByPitch": 1, "stolenBases": 2,
}}}}}}}


def test_hitter_fantasy_score_weighted_composite():
    assert extract_value(BOX_FANTASY, 1, "Hitter Fantasy Score") == 50


def test_hitter_fantasy_score_missing_component_returns_none():
    # A batting group missing one weight key (stolenBases) -> None, never a
    # partial/zero-filled score (repo-wide DNP rule).
    box = {"teams": {"home": {"players": {"ID1": {"stats": {"batting": {
        "hits": 2, "doubles": 0, "triples": 0, "homeRuns": 0, "runs": 1,
        "rbi": 1, "baseOnBalls": 0, "hitByPitch": 0,  # stolenBases absent
    }}}}}}}
    assert extract_value(box, 1, "Hitter Fantasy Score") is None


def test_hitter_fantasy_score_dnp_no_batting_group_returns_none():
    # A pitcher-only / DNP entry has no batting group at all -> None.
    box = {"teams": {"home": {"players": {"ID1": {"stats": {
        "pitching": {"strikeOuts": 5}}}}}}}
    assert extract_value(box, 1, "Hitter Fantasy Score") is None


# ---- 1st Inning Runs Allowed (GUMBO live feed, double-guarded) ---------------
# fetch_actual special-cases this off fetch_live_feed instead of the flat
# boxscore, gating on a Final game and reconciling the feed's all-innings charged
# total against the boxscore pitching 'runs'. No live network.
_FEED_FINAL = {"gameData": {"status": {"abstractGameState": "Final"}},
 "liveData": {"plays": {"allPlays": [
    {"about": {"inning": 1}, "runners": [{"details": {
        "isScoringEvent": True, "responsiblePitcher": {"id": 100}}}]},
    {"about": {"inning": 1}, "runners": [{"details": {
        "isScoringEvent": True, "responsiblePitcher": {"id": 100}}}]},
 ]}}}
_FEED_LIVE = {"gameData": {"status": {"abstractGameState": "Live"}},
 "liveData": _FEED_FINAL["liveData"]}
_BOX_PITCH_2 = {"teams": {"home": {"players": {
    "ID100": {"stats": {"pitching": {"runs": 2}}}}}}}
_BOX_PITCH_5 = {"teams": {"home": {"players": {
    "ID100": {"stats": {"pitching": {"runs": 5}}}}}}}
_INNING_FIELDS = {"Player": "Starter Guy", "Team": "Detroit Tigers",
                  "Prop Type": "1st Inning Runs Allowed", "Line": 0.5,
                  "Direction": "Over", "Game Date": "2026-07-15"}


def _patch_mlb_resolvers(monkeypatch, feed, box, pitcher_id=100, game_pk=777):
    monkeypatch.setattr(gr, "fetch_player_id", lambda name, team=None: pitcher_id)
    monkeypatch.setattr(gr, "fetch_schedule", lambda d: [])
    monkeypatch.setattr(gr, "find_game_pk", lambda games, team: game_pk)
    monkeypatch.setattr(gr, "fetch_live_feed", lambda pk: feed)
    monkeypatch.setattr(gr, "fetch_boxscore", lambda pk: box)


def test_fetch_actual_inning_runs_happy_path(monkeypatch):
    # Final game, feed all-innings charged (2) == boxscore pitching runs (2) ->
    # returns the inning-1 count (2).
    _patch_mlb_resolvers(monkeypatch, _FEED_FINAL, _BOX_PITCH_2)
    assert fetch_actual(_INNING_FIELDS) == 2


def test_fetch_actual_inning_runs_not_final_stays_pending(monkeypatch):
    # Mid-game feed (abstractGameState != Final) -> None (retried next run).
    _patch_mlb_resolvers(monkeypatch, _FEED_LIVE, _BOX_PITCH_2)
    assert fetch_actual(_INNING_FIELDS) is None


def test_fetch_actual_inning_runs_integrity_mismatch_returns_none(monkeypatch):
    # Feed all-innings charged (2) != boxscore pitching runs (5) -> None, never a
    # mis-settled partial count.
    _patch_mlb_resolvers(monkeypatch, _FEED_FINAL, _BOX_PITCH_5)
    assert fetch_actual(_INNING_FIELDS) is None


def test_fetch_actual_canonicalizes_hrrbi_shorthand(monkeypatch):
    # A pick logged under the "H+R+RBI" shorthand must grade via the canonical
    # Hits+Runs+RBIs composite: 2 + 1 + 3 = 6.
    box = {"teams": {"home": {"players": {"ID1": {"stats": {"batting": {
        "hits": 2, "runs": 1, "rbi": 3}}}}}}}
    monkeypatch.setattr(gr, "fetch_player_id", lambda name, team=None: 1)
    monkeypatch.setattr(gr, "fetch_schedule", lambda d: [])
    monkeypatch.setattr(gr, "find_game_pk", lambda games, team: 777)
    monkeypatch.setattr(gr, "fetch_boxscore", lambda pk: box)
    fields = {"Player": "Hitter Guy", "Team": "Detroit Tigers",
              "Prop Type": "H+R+RBI", "Line": 5.5, "Direction": "Over",
              "Game Date": "2026-07-15"}
    assert fetch_actual(fields) == 6


# ---- WNBA per-league fetch dispatch (Task W5) ------------------------------
# Mocked ESPN payloads only -- NO live network. wnba_fetch_actual resolves:
# player -> that day's final games (edge.data.wnba.wnba_day_stats, merged
# across fetch_scoreboard + fetch_boxscore) -> the flat parsed box-score dict
# -> value via the composite-capable calib.REALIZED['wnba'] extractor.

WNBA_SCOREBOARD = {"events": [{
    "id": "401766130",
    "competitions": [{"status": {"type": {"completed": True}}}],
}]}

_WNBA_KEYS = ["points", "rebounds", "assists",
              "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
              "minutes", "steals", "blocks", "turnovers", "fouls"]

WNBA_BOX = {"boxscore": {"players": [{"statistics": [{
    "keys": _WNBA_KEYS,
    "athletes": [
        {"athlete": {"displayName": "A'ja Wilson"}, "starter": True,
         "stats": ["22", "10", "3", "2-4", "32", "1", "2", "3", "2"]},
        {"athlete": {"displayName": "Bench Player"}, "starter": False,
         "didNotPlay": True, "stats": []},
    ],
}]}]}}


def _mock_wnba_fetchers(monkeypatch):
    monkeypatch.setattr(wnba_data, "fetch_scoreboard", lambda date: WNBA_SCOREBOARD)
    monkeypatch.setattr(wnba_data, "fetch_boxscore", lambda gid: WNBA_BOX)


def test_wnba_simple_prop_wins(monkeypatch):
    _mock_wnba_fetchers(monkeypatch)
    fields = {"Player": "A'ja Wilson", "Prop Type": "Points", "Line": 19.5,
              "Direction": "Over", "Game Date": "2026-07-12"}
    assert wnba_fetch_actual(fields) == 22.0


def test_wnba_simple_prop_loses(monkeypatch):
    _mock_wnba_fetchers(monkeypatch)
    fields = {"Player": "A'ja Wilson", "Prop Type": "Rebounds", "Line": 12.5,
              "Direction": "Over", "Game Date": "2026-07-12"}
    assert wnba_fetch_actual(fields) == 10.0


def test_wnba_composite_pra_sums_correctly(monkeypatch):
    # Pts+Rebs+Asts must route through calib.REALIZED['wnba']'s composite
    # extractor: 22 + 10 + 3 = 35.
    _mock_wnba_fetchers(monkeypatch)
    fields = {"Player": "A'ja Wilson", "Prop Type": "Pts+Rebs+Asts", "Line": 35,
              "Direction": "Over", "Game Date": "2026-07-12"}
    assert wnba_fetch_actual(fields) == 35.0


def test_wnba_dnp_returns_none_not_zero(monkeypatch):
    # DNP players are dropped by parse_boxscore_stats -- never zero-filled.
    _mock_wnba_fetchers(monkeypatch)
    fields = {"Player": "Bench Player", "Prop Type": "Points", "Line": 5.5,
              "Direction": "Over", "Game Date": "2026-07-12"}
    assert wnba_fetch_actual(fields) is None


def test_wnba_gradeable_prop_types_matches_realized_registry():
    assert wnba_gradeable_prop_types() == set(calib.REALIZED["wnba"])


def test_wnba_grade_pending_end_to_end_win_loss_push_void(monkeypatch):
    """Full grade_pending loop against mocked ESPN fixtures resolves
    Win/Loss/Push/Void via determine_result -- no live network."""
    _mock_wnba_fetchers(monkeypatch)

    class FakeClient:
        def __init__(self, rows):
            self._rows = rows
            self.graded = {}

        def get_ungraded(self, sport):
            assert sport == "WNBA"
            return self._rows

        def set_grade(self, record_id, result, actual):
            self.graded[record_id] = (result, actual)

    rows = [
        {"id": "r1", "fields": {"Player": "A'ja Wilson", "Prop Type": "Points",
                                 "Line": 19.5, "Direction": "Over",
                                 "Game Date": "2026-07-12"}},
        {"id": "r2", "fields": {"Player": "A'ja Wilson", "Prop Type": "Rebounds",
                                 "Line": 12.5, "Direction": "Over",
                                 "Game Date": "2026-07-12"}},
        {"id": "r3", "fields": {"Player": "A'ja Wilson", "Prop Type": "Pts+Rebs+Asts",
                                 "Line": 35, "Direction": "Over",
                                 "Game Date": "2026-07-12"}},
        {"id": "r4", "fields": {"Player": "Bench Player", "Prop Type": "Points",
                                 "Line": 5.5, "Direction": "Over",
                                 "Game Date": "2026-07-12"}},
    ]
    client = FakeClient(rows)
    summary = grade_pending(client, wnba_fetch_actual, sport="WNBA")
    assert summary == {"graded": 3, "skipped": 1}
    assert client.graded["r1"] == ("Win", 22.0)
    assert client.graded["r2"] == ("Loss", 10.0)
    assert client.graded["r3"] == ("Push", 35.0)
    assert "r4" not in client.graded


# ---- Tennis per-league grade dispatch + the B1 line-aware Void rule ---------
# Mocked ESPN scoreboard (same-day games/sets) + Sackmann mirror (lagged serve
# stats) fixtures only -- NO live network. tennis_fetch_actual resolves:
# player -> that day's realized dict (edge.data.tennis.realized_for_date, split
# cadence + retirement filtering UPSTREAM) -> value via calib.REALIZED['tennis'],
# then applies the spec §6.2/B1 line-aware Void rule for retired matches.


def _espn(player_a, player_b, *, games_a, games_b, sets_a, sets_b,
          retired=False, completed=True, date="2026-07-15", tour="atp"):
    return {"tour": tour, "player_a": player_a, "player_b": player_b,
            "winner": None, "linescore": "", "sets": [],
            "games_a": games_a, "games_b": games_b,
            "total_games": games_a + games_b, "sets_a": sets_a,
            "sets_b": sets_b, "total_sets": sets_a + sets_b,
            "completed": completed, "retired": retired, "walkover": False,
            "surface": "Hard", "best_of": 3, "date": date}


def _patch_tennis_grading(monkeypatch, espn_matches, mirror_rows=None):
    monkeypatch.setattr(tennis_data, "fetch_scoreboard",
                        lambda d, tour: [m for m in espn_matches
                                         if m.get("tour") == tour])
    monkeypatch.setattr(tennis_data, "fetch_sackmann",
                        lambda year, tour: list(mirror_rows or []))


def test_tennis_gradeable_prop_types_matches_realized_registry():
    assert tennis_gradeable_prop_types() == set(calib.REALIZED["tennis"])


def test_tennis_games_sets_settle_same_day_from_espn(monkeypatch):
    # A completed 6-4 6-3: A won 12 games total (6+6). Total Games = 19.
    espn = [_espn("Carlos Alcaraz", "Jannik Sinner",
                  games_a=12, games_b=7, sets_a=2, sets_b=0)]
    _patch_tennis_grading(monkeypatch, espn)
    fields = {"Player": "Carlos Alcaraz", "Prop Type": "Total Games",
              "Line": 20.5, "Direction": "Under", "Game Date": "2026-07-15"}
    assert tennis_fetch_actual(fields) == 19.0


def test_tennis_lag_family_absent_stays_pending(monkeypatch):
    # Aces are LAG-graded off the mirror; before the mirror backfills there is no
    # Sackmann row, so the aces key is ABSENT -> None (never zero-filled) -> the
    # pick stays Pending (retried next run).
    espn = [_espn("Carlos Alcaraz", "Jannik Sinner",
                  games_a=12, games_b=7, sets_a=2, sets_b=0)]
    _patch_tennis_grading(monkeypatch, espn, mirror_rows=[])
    fields = {"Player": "Carlos Alcaraz", "Prop Type": "Aces", "Line": 6.5,
              "Direction": "Over", "Game Date": "2026-07-15"}
    assert tennis_fetch_actual(fields) is None


def test_tennis_retired_over_line_settles_normally(monkeypatch):
    # Retired at 13 total games with a line of 10.5: the OVER was unequivocally
    # determined (13 > 10.5) -> return the numeric actual, settle normally.
    espn = [_espn("Carlos Alcaraz", "Jannik Sinner", games_a=8, games_b=5,
                  sets_a=1, sets_b=0, retired=True, completed=False)]
    _patch_tennis_grading(monkeypatch, espn)
    fields = {"Player": "Carlos Alcaraz", "Prop Type": "Total Games",
              "Line": 10.5, "Direction": "Over", "Game Date": "2026-07-15"}
    assert tennis_fetch_actual(fields) == 13.0


def test_tennis_retired_under_line_returns_void(monkeypatch):
    # Retired at 13 total games with a line of 22.5: NOT determined (13 <= 22.5)
    # -> the VOID sentinel (grade_pending settles "Void", not a spurious under).
    espn = [_espn("Carlos Alcaraz", "Jannik Sinner", games_a=8, games_b=5,
                  sets_a=1, sets_b=0, retired=True, completed=False)]
    _patch_tennis_grading(monkeypatch, espn)
    fields = {"Player": "Carlos Alcaraz", "Prop Type": "Total Games",
              "Line": 22.5, "Direction": "Under", "Game Date": "2026-07-15"}
    assert tennis_fetch_actual(fields) is VOID


def test_tennis_not_gradeable_prop_or_no_date_returns_none(monkeypatch):
    _patch_tennis_grading(monkeypatch, [])
    assert tennis_fetch_actual({"Player": "X", "Prop Type": "Match Winner",
                                "Line": 0.5, "Game Date": "2026-07-15"}) is None
    assert tennis_fetch_actual({"Player": "X", "Prop Type": "Total Games",
                                "Line": 20.5, "Game Date": None}) is None


def test_tennis_grade_pending_end_to_end_settles_void_and_win(monkeypatch):
    """Full grade_pending loop: a retired-under-line pick settles 'Void' via the
    B1 sentinel; a completed pick grades normally; the lag family stays Pending.
    No live network."""
    espn = [
        _espn("Carlos Alcaraz", "Jannik Sinner", games_a=8, games_b=5,
              sets_a=1, sets_b=0, retired=True, completed=False),
    ]
    _patch_tennis_grading(monkeypatch, espn, mirror_rows=[])

    class FakeClient:
        def __init__(self, rows):
            self._rows = rows
            self.graded = {}

        def get_ungraded(self, sport):
            assert sport == "Tennis"
            return self._rows

        def set_grade(self, record_id, result, actual):
            self.graded[record_id] = (result, actual)

    rows = [
        # retired, 13 total games, line 22.5 -> Void (not determined)
        {"id": "v1", "fields": {"Player": "Carlos Alcaraz",
                                "Prop Type": "Total Games", "Line": 22.5,
                                "Direction": "Under", "Game Date": "2026-07-15"}},
        # retired, 13 total games, line 10.5, Over -> determined -> Win
        {"id": "w1", "fields": {"Player": "Carlos Alcaraz",
                                "Prop Type": "Total Games", "Line": 10.5,
                                "Direction": "Over", "Game Date": "2026-07-15"}},
        # aces, mirror not backfilled -> stays Pending (skipped)
        {"id": "p1", "fields": {"Player": "Carlos Alcaraz", "Prop Type": "Aces",
                                "Line": 6.5, "Direction": "Over",
                                "Game Date": "2026-07-15"}},
    ]
    client = FakeClient(rows)
    summary = grade_pending(client, tennis_fetch_actual, sport="Tennis")
    assert summary == {"graded": 2, "skipped": 1}
    assert client.graded["v1"] == ("Void", None)
    assert client.graded["w1"] == ("Win", 13.0)
    assert "p1" not in client.graded
