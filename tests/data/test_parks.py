from edge.data.parks import park_factor


def test_known_hitter_park_above_one():
    assert park_factor("Coors Field") > 1.0


def test_known_pitcher_park_below_one():
    assert park_factor("Oracle Park") < 1.0


def test_unknown_park_is_neutral():
    assert park_factor("Nonexistent Stadium") == 1.0


def test_lookup_is_case_insensitive():
    assert park_factor("coors field") == park_factor("Coors Field")
