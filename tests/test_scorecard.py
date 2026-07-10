from edge.scorecard import build_scorecard


def _pick(result, conf, edge_type, factors, prop, agree, clv):
    return {"fields": {"Result": result, "Confidence %": conf, "Edge Type": edge_type,
                       "Key Factors": factors, "Prop Type": prop,
                       "Model Agreement": agree, "CLV": clv}}


PICKS = ([_pick("Win", 65, "Structural", ["platoon", "park"], "Hits", "agrees", 0.5)] * 6
         + [_pick("Loss", 65, "Structural", ["recent-form"], "Hits", "disagrees", -0.5)] * 6
         + [_pick("Loss", 75, "Situational", ["umpire"], "Total Bases", "agrees", -0.2)] * 2
         + [_pick("Push", 60, "Situational", ["park"], "Total Bases", "agrees", 0.0)])


def test_scorecard_slices_min_n_and_agreement():
    sc = build_scorecard(PICKS)
    assert sc["decided"] == 14                       # push excluded
    assert abs(sc["hit_rate"] - 6 / 14) < 1e-9
    assert sc["by_key_factor"]["platoon"] == {"n": 6, "hit_rate": 1.0, "avg_clv": 0.5}
    assert sc["by_key_factor"]["recent-form"]["hit_rate"] == 0.0
    assert "umpire" not in sc["by_key_factor"]       # n=2 < min_n
    assert sc["by_model_agreement"]["agrees"]["n"] == 8
    assert sc["by_confidence"]["60s"]["n"] == 12
    assert sc["note"] is None


def test_working_and_not_working_lines():
    sc = build_scorecard(PICKS)
    assert any(s.startswith("platoon (avg CLV +0.5") for s in sc["working"])
    assert any(s.startswith("recent-form (avg CLV -0.5") for s in sc["not_working"])


def test_insufficient_sample_says_so():
    sc = build_scorecard(PICKS[:4])
    assert sc["decided"] == 4
    assert sc["note"] == "insufficient sample — priors unchanged"
    assert "by_key_factor" not in sc


def test_partial_clv_coverage_is_honest():
    # "weather": 6 rows total, but only 3 carry a CLV value (the rest are
    # snapshot name-misses — graded but CLV-less). "injury-report": 5 rows,
    # none carry CLV at all.
    picks = (
        [_pick("Win", 70, "Structural", ["weather"], "Hits", "agrees", 3.0)] * 3
        + [_pick("Win", 70, "Structural", ["weather"], "Hits", "agrees", None)] * 3
        + [_pick("Win", 70, "Structural", ["injury-report"], "Hits", "agrees", None)] * 5
    )
    sc = build_scorecard(picks)

    assert sc["decided"] == 11
    # n counts all rows in the slice; avg_clv is the mean over CLV-carrying rows only.
    assert sc["by_key_factor"]["weather"] == {"n": 6, "hit_rate": 1.0, "avg_clv": 3.0}
    # A slice with zero CLV-carrying rows reports avg_clv: None, not a fabricated average.
    assert sc["by_key_factor"]["injury-report"] == {"n": 5, "hit_rate": 1.0, "avg_clv": None}

    # The working line must show the CLV-carrying count (3), not the slice's n (6).
    assert any(s.startswith("weather (avg CLV +3, 3 picks)") for s in sc["working"])
    # A CLV-less factor can't be ranked (no avg_clv to sort on), so it appears in neither list.
    assert not any("injury-report" in s for s in sc["working"] + sc["not_working"])
