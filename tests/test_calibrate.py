from edge.calibrate import calibrate

PICKS = [
    {"result": "Win",  "confidence": 68, "edge_type": "Structural",
     "prop_type": "Strikeouts", "direction": "OVER", "model_correct": True, "baseline_correct": True},
    {"result": "Loss", "confidence": 66, "edge_type": "Structural",
     "prop_type": "Strikeouts", "direction": "OVER", "model_correct": False, "baseline_correct": True},
    {"result": "Win",  "confidence": 61, "edge_type": "Situational",
     "prop_type": "Hits", "direction": "UNDER", "model_correct": True, "baseline_correct": False},
    {"result": "Push", "confidence": 60, "edge_type": "Statistical",
     "prop_type": "Hits", "direction": "OVER", "model_correct": None, "baseline_correct": None},
]


def test_overall_hit_rate_excludes_push():
    rep = calibrate(PICKS)
    assert rep["sample"] == 4
    assert rep["decided"] == 3            # push excluded
    assert abs(rep["hit_rate"] - 2/3) < 1e-9


def test_model_vs_baseline_tracked():
    rep = calibrate(PICKS)
    assert abs(rep["model_correct_rate"] - 2/3) < 1e-9
    assert abs(rep["baseline_correct_rate"] - 2/3) < 1e-9


def test_breakdown_by_edge_type():
    rep = calibrate(PICKS)
    assert rep["by_edge_type"]["Structural"]["decided"] == 2


def test_small_sample_flag():
    rep = calibrate(PICKS)
    assert rep["below_threshold"] is True   # < 50 decided
