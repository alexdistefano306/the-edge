from edge.data.teams import full_name


def test_known_abbreviations_expand():
    assert full_name("TB") == "Tampa Bay Rays"
    assert full_name("DET") == "Detroit Tigers"
    assert full_name("nyy") == "New York Yankees"  # case-insensitive


def test_unknown_passes_through_and_none_is_none():
    assert full_name("ZZZ") == "ZZZ"
    assert full_name(None) is None
