# tests/test_scan.py
from edge.scan import _to_reasoning_packet


def test_reasoning_packet_meta_carries_edge():
    entry = {
        "player": "x", "team": None, "opponent": None, "prop_type": "Hits",
        "projection": {"prob_over": 0.6}, "recent_form": None, "splits": None,
        "opponent_context": None, "conditions": None, "inputs": None, "data_gaps": [],
        "line": 1.5, "book": "Underdog", "player_id": 1,
        "edge": {"side": "over", "my_p": 0.6,
                 "best": {"platform": "Underdog", "breakeven": 0.53, "edge": 0.07}},
    }
    pkt = _to_reasoning_packet(entry)
    # edge lives in meta (non-blind), not in the blind reasoning_view
    assert pkt["meta"]["edge"]["best"]["edge"] == 0.07
    assert "edge" not in pkt["reasoning_view"]
