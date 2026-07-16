import json
import edge.settle_run_cli as settle_cli
import edge.grade_run_cli as gr
from edge.settle_run import leg_outcome, settle_pending


class FakeClient:
    def __init__(self, pending):
        self._pending = pending
        self.settled = []

    def get_pending(self):
        return self._pending

    def parse_legs(self, rec):
        return json.loads(rec["fields"]["Legs"])

    def settle(self, rec_id, result, hits, pl):
        self.settled.append((rec_id, result, hits, pl))


def _leg(player, team, prop_type, line, side):
    return {"player": player, "team": team, "prop_type": prop_type,
            "line": line, "side": side, "multiplier": 1}


def _bet(rec_id, platform, play_type, size, stake, mult, legs, date="2026-06-25"):
    return {"id": rec_id, "fields": {
        "Date": date, "Platform": platform, "Play Type": play_type, "Size": size,
        "Stake": stake, "Multiplier": mult, "Result": "Pending", "Legs": json.dumps(legs)}}


def test_leg_outcome_grades_hit_from_value():
    fv = lambda p, t, pt, d: 7
    assert leg_outcome(_leg("A", "Tigers", "Strikeouts", 6.5, "over"), "2026-06-25", fetch_value=fv) is True


def test_leg_outcome_none_when_value_missing():
    fv = lambda p, t, pt, d: None
    assert leg_outcome(_leg("A", "Tigers", "Strikeouts", 6.5, "over"), "2026-06-25", fetch_value=fv) is None


def test_settle_pending_settles_a_clean_win():
    legs = [_leg("A", "Tigers", "Strikeouts", 6.5, "over"), _leg("B", "Rays", "Hits", 1.5, "over")]
    client = FakeClient([_bet("rec1", "Underdog", "Power", 2, 20, 4.04, legs)])
    summary = settle_pending(client, lambda p, t, pt, d: 10)  # both legs clear their lines
    assert summary["settled"] == 1
    rec_id, result, hits, pl = client.settled[0]
    assert rec_id == "rec1" and result == "Win" and hits == 2
    assert abs(pl - (20 * 4.04 - 20)) < 1e-6


def test_settle_pending_skips_when_boxscore_missing():
    legs = [_leg("A", "Tigers", "Strikeouts", 6.5, "over")]
    client = FakeClient([_bet("rec1", "Underdog", "Power", 1, 20, 3.5, legs)])
    summary = settle_pending(client, lambda p, t, pt, d: None)  # box score not posted yet
    assert summary["skipped"] == 1 and client.settled == []


def test_settle_pending_settles_flex_partial():
    legs = [_leg("A", "T", "Hits", 1.5, "over"), _leg("B", "T", "Hits", 1.5, "over"),
            _leg("C", "T", "Hits", 1.5, "over"), _leg("D", "T", "Hits", 1.5, "over")]
    client = FakeClient([_bet("rec1", "Underdog", "Flex", 4, 20, 6.0, legs)])
    calls = {"n": 0}

    def fv(p, t, pt, d):
        calls["n"] += 1
        return 2 if calls["n"] <= 3 else 0  # 3 over the line, last under -> 1 miss

    summary = settle_pending(client, fv)
    assert summary["settled"] == 1
    rec_id, result, hits, pl = client.settled[0]
    assert rec_id == "rec1" and result == "Partial" and hits == 3
    assert abs(pl - (20 * 1.5 - 20)) < 1e-6  # FLEX_1[4]=1.5, surviving legs all 1.0x


# ---- settle_run_cli.fetch_value (the real fetcher) ---------------------------
# Monkeypatched resolvers only -- NO live network. fetch_value must mirror
# grade_run_cli.fetch_actual: canonicalize the leg's prop type (a slip logged
# under the "H+R+RBI" shorthand settles via the Hits+Runs+RBIs composite) and
# dispatch 1st Inning Runs Allowed to the shared Final-gated live-feed path.


def _patch_settle_resolvers(monkeypatch, box, feed=None, player_id=1, game_pk=777):
    # player/game resolution is imported into settle_run_cli's namespace ...
    monkeypatch.setattr(settle_cli, "fetch_player_id", lambda name, team=None: player_id)
    monkeypatch.setattr(settle_cli, "fetch_schedule", lambda d: [])
    monkeypatch.setattr(settle_cli, "find_game_pk", lambda games, team: game_pk)
    monkeypatch.setattr(settle_cli, "fetch_boxscore", lambda pk: box)
    # ... but the shared inning-runs helper lives in grade_run_cli, whose module
    # globals do the live-feed + cross-check fetches.
    if feed is not None:
        monkeypatch.setattr(gr, "fetch_live_feed", lambda pk: feed)
        monkeypatch.setattr(gr, "fetch_boxscore", lambda pk: box)


def test_fetch_value_canonicalizes_hrrbi_shorthand(monkeypatch):
    # 2 hits + 1 run + 3 RBIs = 6 via the canonical composite.
    box = {"teams": {"home": {"players": {"ID1": {"stats": {"batting": {
        "hits": 2, "runs": 1, "rbi": 3}}}}}}}
    _patch_settle_resolvers(monkeypatch, box)
    assert settle_cli.fetch_value("Hitter Guy", "Detroit Tigers",
                                  "H+R+RBI", "2026-07-15") == 6


def test_fetch_value_inning_runs_settles_via_live_feed_when_final(monkeypatch):
    feed = {"gameData": {"status": {"abstractGameState": "Final"}},
            "liveData": {"plays": {"allPlays": [
                {"about": {"inning": 1}, "runners": [{"details": {
                    "isScoringEvent": True, "runner": {"id": 9},
                    "responsiblePitcher": {"id": 1}}}]},
            ]}}}
    box = {"teams": {"home": {"players": {"ID1": {"stats": {
        "pitching": {"runs": 1}}}}}}}
    _patch_settle_resolvers(monkeypatch, box, feed=feed)
    assert settle_cli.fetch_value("Starter Guy", "Detroit Tigers",
                                  "1st Inning Runs Allowed", "2026-07-15") == 1


def test_fetch_value_inning_runs_not_final_returns_none(monkeypatch):
    # Mid-game feed -> None (slip stays Pending, retried next run).
    feed = {"gameData": {"status": {"abstractGameState": "Live"}},
            "liveData": {"plays": {"allPlays": []}}}
    box = {"teams": {"home": {"players": {"ID1": {"stats": {
        "pitching": {"runs": 0}}}}}}}
    _patch_settle_resolvers(monkeypatch, box, feed=feed)
    assert settle_cli.fetch_value("Starter Guy", "Detroit Tigers",
                                  "1st Inning Runs Allowed", "2026-07-15") is None
