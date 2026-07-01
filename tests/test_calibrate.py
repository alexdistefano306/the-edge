from edge.calibrate import calibrate, picks_from_rows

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


def test_reliability_buckets_by_confidence_decade():
    rep = calibrate(PICKS)
    # PICKS: Win@68, Loss@66 -> 60s bucket; Win@61 -> 60s too; Push excluded
    assert rep["by_confidence"]["60s"]["decided"] == 3
    assert rep["by_confidence"]["60s"]["wins"] == 2
    assert abs(rep["by_confidence"]["60s"]["hit_rate"] - 2/3) < 1e-9


def test_reliability_excludes_none_confidence():
    rep = calibrate([{"result": "Win", "confidence": None, "edge_type": "X",
                      "prop_type": "Hits", "direction": "OVER",
                      "model_correct": True, "baseline_correct": None}])
    assert rep["by_confidence"] == {}


ROWS = [
    {"fields": {"Result": "Win", "Direction": "OVER", "Prop Type": "Strikeouts",
                "Confidence %": 65, "Baseline Lean": "OVER"}},
    {"fields": {"Result": "Loss", "Direction": "OVER", "Prop Type": "Hits",
                "Confidence %": 60, "Baseline Lean": "UNDER"}},
    {"fields": {"Result": "Pending", "Direction": "OVER", "Prop Type": "Hits"}},
]


def test_picks_from_rows_excludes_pending_and_maps_model_correct():
    picks = picks_from_rows(ROWS)
    assert len(picks) == 2
    assert picks[0]["model_correct"] is True
    assert picks[1]["model_correct"] is False


def test_baseline_correct_from_stored_lean():
    picks = picks_from_rows(ROWS)
    # row0: Win on OVER -> winning side OVER; baseline OVER -> correct
    assert picks[0]["baseline_correct"] is True
    # row1: Loss on OVER -> winning side UNDER; baseline UNDER -> correct
    assert picks[1]["baseline_correct"] is True


def test_rows_round_trip_into_calibrate():
    rep = calibrate(picks_from_rows(ROWS))
    assert rep["sample"] == 2 and rep["decided"] == 2
