# tests/test_scan.py
from edge.scan import _to_reasoning_packet


def test_reasoning_packet_meta_carries_edge():
    entry = {
        "player": "x", "team": None, "opponent": None, "prop_type": "Hits",
        "projection": {"mu": 1.5, "prob_over": 0.6, "variance_class": "med", "lean": "OVER"}, "recent_form": None, "splits": None,
        "opponent_context": None, "conditions": None, "inputs": None, "data_gaps": [],
        "line": 1.5, "book": "Underdog", "player_id": 1, "matchup": None,
        "edge": {"side": "over", "my_p": 0.6,
                 "best": {"platform": "Underdog", "breakeven": 0.53, "edge": 0.07}},
    }
    pkt = _to_reasoning_packet(entry)
    # edge lives in meta (non-blind), not in the blind reasoning_view
    assert pkt["meta"]["edge"]["best"]["edge"] == 0.07
    assert "edge" not in pkt["reasoning_view"]


def _entry():
    return {
        "player": "P", "team": "DET", "opponent": "CLE", "prop_type": "Strikeouts",
        "line": 6.5, "book": "Underdog", "player_id": 1, "edge": None,
        "projection": {"mu": 6.2, "prob_over": 0.71, "variance_class": "stable", "lean": "OVER"},
        "recent_form": {"stat_key": "strikeOuts", "sample": 2, "over_count": 1,
                        "over_rate_vs_current_line": 0.5, "l5_avg": 6.0, "l15_avg": 5.8,
                        "games": [{"date": "2026-06-28", "opp": "CLE", "value": 7, "over": True},
                                  {"date": "2026-06-22", "opp": "KC", "value": 5, "over": False}]},
        "splits": None, "opponent_context": None, "conditions": None,
        "inputs": {"model": "pitcher_k"}, "data_gaps": [], "matchup": None,
    }


def test_reasoning_packet_strips_line_derived_fields():
    rv = _to_reasoning_packet(_entry())["reasoning_view"]
    assert rv["projection"] == {"mu": 6.2, "variance_class": "stable"}          # no prob_over/lean
    assert "over_count" not in rv["recent_form"]
    assert "over_rate_vs_current_line" not in rv["recent_form"]
    assert rv["recent_form"]["games"][0] == {"date": "2026-06-28", "opp": "CLE", "value": 7}


def test_reasoning_packet_meta_keeps_line_for_the_reveal():
    pkt = _to_reasoning_packet(_entry())
    assert pkt["meta"]["line"] == 6.5


def test_season_tracks_the_current_year():
    from datetime import datetime
    from edge.scan import SEASON
    assert SEASON == datetime.now().year   # ET vs local can't differ by a year mid-season


from edge.scan import hitter_platoon


def test_hitter_platoon_computes_factor_and_block():
    platoon = {"vl": {"pa": 120, "hits_per_pa": 0.30, "tb_per_pa": 0.50}}
    mult, block = hitter_platoon(platoon, "L", "hits_per_pa", 0.25)
    assert abs(mult - 1.1333) < 1e-3
    assert block["opp_starter_hand"] == "L"
    assert block["vs_hand"] == {"pa": 120, "rate": 0.3}
    assert block["overall"]["rate"] == 0.25
    assert abs(block["factor_applied"] - round(mult, 3)) < 1e-9


def test_hitter_platoon_neutral_when_hand_or_split_missing():
    assert hitter_platoon({}, "L", "hits_per_pa", 0.25) == (1.0, None)
    assert hitter_platoon({"vl": {"pa": 120, "hits_per_pa": 0.3}}, None, "hits_per_pa", 0.25) == (1.0, None)


def test_reasoning_packet_carries_league():
    entry = _entry()
    entry["league"] = "mlb"
    pkt = _to_reasoning_packet(entry)
    assert pkt["reasoning_view"]["league"] == "mlb"


def test_reasoning_packet_carries_matchup():
    entry = _entry()          # the existing fixture helper in this file
    entry["matchup"] = {"lineup": {"slot": 2, "posted": True}}
    pkt = _to_reasoning_packet(entry)
    assert pkt["reasoning_view"]["matchup"] == {"lineup": {"slot": 2, "posted": True}}


def test_apply_calibration_injects_cal_p():
    from edge.scan import apply_calibration
    proj = {"mu": 6.2, "prob_over": 0.71, "variance_class": "stable"}
    weights = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]        # identity-ish: sigmoid(logit(p)) = p
    out = apply_calibration(proj, "Strikeouts", weights)
    assert abs(out["cal_p"] - 0.71) < 1e-3
    assert apply_calibration(dict(proj), "Strikeouts", None)["cal_p"] is None
