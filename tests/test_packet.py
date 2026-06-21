from edge.packet import build_packet

PROP = {"player": "Tarik Skubal", "prop_type": "Strikeouts", "line": 6.5,
        "platform": "PrizePicks", "team": "Detroit Tigers",
        "opponent": "Cleveland Guardians", "player_id": 669373}

PROJECTION = {"mu": 7.4, "prob_over": 0.62, "variance_class": "stable"}
BASE_RATES = {"player_over_rate": 0.70, "prop_type_base_rate": 0.55}
CONTEXT = {"venue": "Comerica Park", "park_factor": 0.97,
           "opp_k_pct": 0.245, "data_gaps": []}


def test_reasoning_view_has_no_line():
    pkt = build_packet(PROP, PROJECTION, BASE_RATES, CONTEXT)
    assert "line" not in pkt["reasoning_view"]
    assert pkt["reasoning_view"]["prop_type"] == "Strikeouts"
    assert pkt["reasoning_view"]["projection"]["prob_over"] == 0.62


def test_meta_holds_line_and_ids():
    pkt = build_packet(PROP, PROJECTION, BASE_RATES, CONTEXT)
    assert pkt["meta"]["line"] == 6.5
    assert pkt["meta"]["player_id"] == 669373
    assert pkt["meta"]["platform"] == "PrizePicks"


def test_data_gaps_carried_through():
    ctx = dict(CONTEXT, data_gaps=["umpire unknown"])
    pkt = build_packet(PROP, PROJECTION, BASE_RATES, ctx)
    assert pkt["reasoning_view"]["data_gaps"] == ["umpire unknown"]
