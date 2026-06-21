VARIANCE_WEIGHT = {"stable": 1.0, "medium": 0.85, "volatile": 0.7}


def prerank_score(prob_over, variance_class):
    """Distance of P(over) from a coin flip, discounted by prop variance."""
    edge = abs(prob_over - 0.5)
    return edge * VARIANCE_WEIGHT.get(variance_class, 0.85)


def prerank(items, top_n=12):
    """Sort prop dicts (need prob_over + variance_class) by score, keep top_n."""
    scored = sorted(
        items,
        key=lambda it: prerank_score(it["prob_over"], it["variance_class"]),
        reverse=True,
    )
    return scored[:top_n]
