from edge.stats import poisson_prob_over


def expected_batters_faced(expected_ip, opp_obp=0.320):
    """Batters faced ~= outs / (1 - on-base rate). outs = IP * 3."""
    outs = expected_ip * 3.0
    return outs / (1.0 - opp_obp)


def project_pitcher_ks(k_pct, expected_ip, opp_obp=0.320, opp_k_factor=1.0):
    """Expected strikeouts = (K% * opponent-lineup matchup) * batters faced."""
    return k_pct * opp_k_factor * expected_batters_faced(expected_ip, opp_obp)


def pitcher_prob_over(line, k_pct, expected_ip, opp_obp=0.320, opp_k_factor=1.0):
    mu = project_pitcher_ks(k_pct, expected_ip, opp_obp, opp_k_factor)
    return poisson_prob_over(line, mu)
