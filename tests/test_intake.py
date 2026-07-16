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


def test_variance_class_explicit_mlb_league_matches_default():
    # league='mlb' is the implicit default every existing caller relies on.
    assert variance_class("Hits", "mlb") == variance_class("Hits") == "medium"
    assert variance_class("Home Runs", "mlb") == "volatile"


def test_variance_class_new_mlb_props():
    # 1st-inning runs allowed is a tiny-count event stat -> volatile; hitter
    # fantasy score is a many-component aggregate -> medium (matches WNBA's).
    assert variance_class("1st Inning Runs Allowed", "mlb") == "volatile"
    assert variance_class("Hitter Fantasy Score", "mlb") == "medium"


def test_variance_class_wnba_registered_and_default():
    # Real WNBA classes land in Task W3 (research confidence tiers): points/PRA
    # highest-confidence -> 'stable'; 3PM streaky -> 'volatile'; rebounds 'medium'.
    assert variance_class("Points", "wnba") == "stable"
    assert variance_class("Pts+Rebs+Asts", "wnba") == "stable"
    assert variance_class("3-Pointers Made", "wnba") == "volatile"
    assert variance_class("Rebounds", "wnba") == "medium"
    # a WNBA prop with no explicit bucket still falls through to the default.
    assert variance_class("Some New WNBA Prop", "wnba") == "medium"


def test_variance_class_unregistered_league_defaults_to_medium():
    assert variance_class("Kills", "lol") == "medium"
