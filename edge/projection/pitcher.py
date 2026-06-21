from edge.stats import poisson_prob_over


def expected_batters_faced(expected_ip, opp_obp=0.320):
    """Batters faced ~= outs / (1 - on-base rate). outs = IP * 3."""
    outs = expected_ip * 3.0
    return outs / (1.0 - opp_obp)


def project_pitcher_ks(k_pct, expected_ip, opp_obp=0.320):
    """Expected strikeouts = K% * batters faced."""
    return k_pct * expected_batters_faced(expected_ip, opp_obp)


def pitcher_prob_over(line, k_pct, expected_ip, opp_obp=0.320):
    mu = project_pitcher_ks(k_pct, expected_ip, opp_obp)
    return poisson_prob_over(line, mu)
