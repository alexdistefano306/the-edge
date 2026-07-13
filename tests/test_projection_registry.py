from edge.live import project_prop
from edge.projection.registry import get_projector


def test_mlb_projector_matches_live_project_prop_for_strikeouts():
    prop = {"prop_type": "Strikeouts", "line": 6.5}
    stats = {"k_pct": 0.30, "expected_ip": 6.0, "opp_obp": 0.31}
    assert get_projector("mlb").project(prop, stats) == project_prop(prop, stats)


def test_mlb_projector_matches_live_project_prop_for_hits():
    prop = {"prop_type": "Hits", "line": 0.5}
    stats = {"per_pa_rate": 0.24, "expected_pa": 4.3}
    assert get_projector("mlb").project(prop, stats) == project_prop(prop, stats)


def test_wnba_projector_registered():
    # Registered as of Task W3; get_projector still returns None for a league
    # with no projector (e.g. tennis), which the scan loop uses as its gate.
    proj = get_projector("wnba")
    assert proj is not None
    assert "Points" in proj.projectable
    assert get_projector("tennis") is None
