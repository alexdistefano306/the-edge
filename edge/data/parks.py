# Run-scoring park factors (1.0 = neutral). Source: multi-year park factor
# consensus; refine from data in a later phase.
PARK_FACTORS = {
    "coors field": 1.15,
    "great american ball park": 1.07,
    "fenway park": 1.05,
    "yankee stadium": 1.04,
    "globe life field": 1.02,
    "wrigley field": 1.01,
    "dodger stadium": 0.98,
    "petco park": 0.96,
    "oracle park": 0.93,
    "tropicana field": 0.95,
}


def park_factor(venue_name):
    """Return the run-scoring park factor for a venue, 1.0 if unknown."""
    if not venue_name:
        return 1.0
    return PARK_FACTORS.get(str(venue_name).strip().lower(), 1.0)
