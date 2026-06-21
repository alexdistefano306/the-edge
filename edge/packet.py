def build_packet(prop, projection, base_rates, context):
    """Assemble a per-prop packet. The prop LINE is kept out of reasoning_view
    so Claude projects blind, then is revealed via meta after."""
    return {
        "reasoning_view": {
            "player": prop["player"],
            "team": prop.get("team"),
            "opponent": prop.get("opponent"),
            "prop_type": prop["prop_type"],
            "projection": {
                "mu": projection["mu"],
                "prob_over": projection["prob_over"],
                "variance_class": projection["variance_class"],
            },
            "base_rates": base_rates,
            "context": {
                "venue": context.get("venue"),
                "park_factor": context.get("park_factor"),
                "opp_k_pct": context.get("opp_k_pct"),
            },
            "data_gaps": context.get("data_gaps", []),
        },
        "meta": {
            "line": prop["line"],
            "platform": prop.get("platform"),
            "player_id": prop.get("player_id"),
            "baseline_lean": None,  # filled by caller using baseline_lean()
        },
    }
