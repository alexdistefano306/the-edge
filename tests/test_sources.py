from edge.sources import normalize_prop, merge_boards, lines_by_player_stat


def test_merge_dedups_identical_props():
    pp = [normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks")]
    ud = [normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks")]  # dup
    merged = merge_boards(pp, ud)
    assert len(merged) == 1


def test_merge_keeps_same_prop_at_different_line_or_book():
    pp = [normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks")]
    ud = [normalize_prop("Tarik Skubal", "Strikeouts", 7.0, "Underdog")]
    merged = merge_boards(pp, ud)
    assert len(merged) == 2


def test_lines_by_player_stat_groups_across_books():
    props = [
        normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks"),
        normalize_prop("Tarik Skubal", "Strikeouts", 7.0, "Underdog"),
    ]
    grouped = lines_by_player_stat(props)
    entry = grouped[("Tarik Skubal", "Strikeouts")]
    assert {e["platform"] for e in entry} == {"PrizePicks", "Underdog"}
    assert {e["line"] for e in entry} == {6.5, 7.0}
