from edge.pipeline import assemble_focus_set

PROPS = [
    {"player": "A", "prop_type": "Strikeouts", "line": 6.5},
    {"player": "B", "prop_type": "Hits", "line": 1.5},
    {"player": "C", "prop_type": "Total Bases", "line": 1.5},
]

PROJ = {
    "A": {"mu": 8.0, "prob_over": 0.80, "variance_class": "stable"},
    "B": {"mu": 1.1, "prob_over": 0.55, "variance_class": "medium"},
    "C": {"mu": 1.0, "prob_over": 0.52, "variance_class": "volatile"},
}


def project(prop):
    return PROJ.get(prop["player"])


def context_for(prop):
    return {
        "venue": "Test Park",
        "base_rates": {"player_over_rate": 0.6},
        "season_avg": 7.0 if prop["player"] == "A" else 1.0,
    }


def test_ranks_and_truncates():
    out = assemble_focus_set(PROPS, project, context_for, top_n=2)
    assert len(out) == 2
    # A has the biggest stable edge -> ranked first
    assert out[0]["reasoning_view"]["player"] == "A"
    # line stays out of the reasoning view (blind projection contract)
    assert "line" not in out[0]["reasoning_view"]


def test_drops_props_with_no_projection():
    props = PROPS + [{"player": "Z", "prop_type": "Hits", "line": 0.5}]
    out = assemble_focus_set(props, project, context_for, top_n=10)
    players = [p["reasoning_view"]["player"] for p in out]
    assert "Z" not in players  # project() returns None for Z


def test_baseline_lean_attached_from_season_avg():
    out = assemble_focus_set([PROPS[0]], project, context_for, top_n=1)
    # season_avg 7.0 > line 6.5 -> OVER
    assert out[0]["meta"]["baseline_lean"] == "OVER"
