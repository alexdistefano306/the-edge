from edge.stats import poisson_prob_over


def project_hitter_stat(per_pa_rate, expected_pa=4.3, park_factor=1.0, platoon_mult=1.0):
    """Expected count = per-PA rate * expected PA * park * platoon adjustments."""
    return per_pa_rate * expected_pa * park_factor * platoon_mult


def hitter_prob_over(line, per_pa_rate, expected_pa=4.3, park_factor=1.0, platoon_mult=1.0):
    mu = project_hitter_stat(per_pa_rate, expected_pa, park_factor, platoon_mult)
    return poisson_prob_over(line, mu)
