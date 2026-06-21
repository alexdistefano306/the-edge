from edge.intake import parse_props_input, variance_class


def test_parse_basic_line():
    rows = parse_props_input("Tarik Skubal | Strikeouts | 6.5 | PrizePicks")
    assert rows[0] == {"player": "Tarik Skubal", "prop_type": "Strikeouts",
                       "line": 6.5, "platform": "PrizePicks"}


def test_parse_skips_blanks_and_comments():
    text = "# header\n\nGerrit Cole | Strikeouts | 7.5 | Underdog\n"
    rows = parse_props_input(text)
    assert len(rows) == 1
    assert rows[0]["player"] == "Gerrit Cole"


def test_platform_defaults_when_missing():
    rows = parse_props_input("Aaron Judge | Total Bases | 1.5")
    assert rows[0]["platform"] == "Unspecified"


def test_variance_class_known_and_default():
    assert variance_class("Strikeouts") == "stable"
    assert variance_class("Home Runs") == "volatile"
    assert variance_class("Some New Prop") == "medium"
