"""Assembly orchestration: intake -> projection -> packet -> pre-rank.

The live data/projection wiring is INJECTED via the `project` and `context_for`
callables, so this orchestration is fully unit-testable offline. A production
caller passes callables that hit edge.data.mlb + edge.projection.*; tests pass stubs.
"""
from edge.packet import build_packet
from edge.prerank import prerank_score
from edge.projection.baseline import baseline_lean


def assemble_focus_set(props, project, context_for, top_n=12):
    """Build the ranked focus set of packets to hand to The Edge v3.0.

    props:            parsed prop dicts (edge.intake.parse_props_input), optionally
                      enriched upstream with team/opponent/player_id.
    project(prop)     -> {'mu','prob_over','variance_class'}, or None to drop the prop.
    context_for(prop) -> context dict; may include 'base_rates', 'data_gaps',
                         and 'season_avg' (used to attach the baseline lean).

    Returns the top_n packets (build_packet output), ranked by pre-rank score.
    Each packet keeps the prop LINE out of reasoning_view; meta.baseline_lean is
    set when context supplies 'season_avg'.
    """
    scored = []
    for prop in props:
        proj = project(prop)
        if proj is None:
            continue
        ctx = context_for(prop)
        packet = build_packet(prop, proj, ctx.get("base_rates", {}), ctx)
        if "season_avg" in ctx:
            packet["meta"]["baseline_lean"] = baseline_lean(ctx["season_avg"], prop["line"])
        score = prerank_score(proj["prob_over"], proj["variance_class"])
        scored.append((score, packet))
    scored.sort(key=lambda sp: sp[0], reverse=True)
    return [packet for _, packet in scored[:top_n]]
