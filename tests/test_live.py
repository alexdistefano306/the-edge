from edge.live import classify_prop, project_prop


def test_classify_pitcher_vs_hitter():
    assert classify_prop("Strikeouts") == "pitcher"
    assert classify_prop("Walks Allowed") == "pitcher"
    assert classify_prop("Hits") == "hitter"
    assert classify_prop("Total Bases") == "hitter"


def test_project_pitcher_strikeouts():
    prop = {"prop_type": "Strikeouts", "line": 6.5}
    stats = {"k_pct": 0.30, "expected_ip": 6.0, "opp_obp": 0.31}
    proj = project_prop(prop, stats)
    assert proj["variance_class"] == "stable"
    assert proj["mu"] > 0
    assert 0.0 < proj["prob_over"] < 1.0


def test_project_hitter_hits():
    prop = {"prop_type": "Hits", "line": 0.5}
    stats = {"per_pa_rate": 0.24, "expected_pa": 4.3}
    proj = project_prop(prop, stats)
    assert proj["variance_class"] == "medium"
    assert 0.0 < proj["prob_over"] < 1.0


def test_unprojectable_pitcher_prop_returns_none():
    # gradeable, but no numeric projector yet -> None (so it's skipped, not faked)
    prop = {"prop_type": "Pitching Outs", "line": 17.5}
    assert project_prop(prop, {"k_pct": 0.3, "expected_ip": 6.0}) is None
