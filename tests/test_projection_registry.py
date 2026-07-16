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
    # Registered as of Task W3; get_projector still returns None for an
    # UNREGISTERED league, which the scan loop uses as its per-league gate.
    proj = get_projector("wnba")
    assert proj is not None
    assert "Points" in proj.projectable
    assert get_projector("no_such_league") is None


def test_tennis_projector_registered():
    # Registered as of Task T5 (landed together with make_tennis_enricher so it
    # is never registered-but-inert). Lazily materialized to break the
    # registry<->tennis import cycle (registry._LAZY_PROJECTORS).
    proj = get_projector("tennis")
    assert proj is not None
    assert set(proj.projectable) == {
        "Total Games", "Games Won", "Total Sets", "Sets Won",
        "Aces", "Double Faults", "Break Points Won"}
    assert proj.stat_key["Total Games"] == "total_games"


def test_lol_projector_registered():
    proj = get_projector("lol")
    assert proj is not None
    assert set(proj.projectable) == {
        "Kills (Maps 1-2)", "Kills (Map 1)", "Assists (Maps 1-2)"}
    assert proj.stat_key["Kills (Map 1)"] == "kills"
    assert proj.classify("Assists (Maps 1-2)") == "assists"
