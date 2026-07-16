import pytest

from edge.sources import (normalize_prop, merge_boards, lines_by_player_stat,
                          dedupe_props, canonical_stat)


@pytest.mark.parametrize("league", ["mlb", "wnba", "lol", "cs2", "tennis"])
def test_canonical_stat_idempotent_on_realized_registry_names(league):
    # grade_run_cli.main() canonicalizes every row's Prop Type before the
    # ungradeable-warning check, for EVERY league in DISPATCH — that is only safe
    # if canonical_stat is a no-op on names already canonical. Pin the invariant
    # for every stat registry key so a future alias can't silently rewrite a
    # canonical name into something the gradeable set doesn't contain.
    import edge.calib as calib
    for name in calib.REALIZED[league]:
        assert canonical_stat(name) == name


def test_canonical_stat_maps_pinnacle_vocabulary():
    # Pinnacle's MLB labels differ from the DFS boards' on two stats; both must
    # land on the canonical names or their props never join the consensus.
    assert canonical_stat("Total Strikeouts") == "Strikeouts"
    assert canonical_stat("Earned Runs") == "Earned Runs Allowed"
    assert canonical_stat("Pitching Outs") == "Pitching Outs"
    assert canonical_stat("Total Bases") == "Total Bases"


def test_canonical_stat_maps_dk_sportscontent_vocabulary():
    # DK's browser-fetched sportscontent API ships marketType.name as "<Stat> O/U";
    # these must land on the same canonical names as the other books' aliases.
    assert canonical_stat("Strikeouts Thrown O/U") == "Strikeouts"
    assert canonical_stat("Total Bases O/U") == "Total Bases"
    assert canonical_stat("Hits O/U") == "Hits"
    assert canonical_stat("Home Runs O/U") == "Home Runs"
    assert canonical_stat("RBIs O/U") == "RBIs"
    # Unknown DK labels pass through unchanged rather than erroring.
    assert canonical_stat("Some New DK Market O/U") == "Some New DK Market O/U"


def test_canonical_stat_maps_wnba_vocabulary():
    assert canonical_stat("Pts+Rebs+Asts") == "Pts+Rebs+Asts"           # PP
    assert canonical_stat("Points + Rebounds") == "Pts+Rebs"            # UD
    assert canonical_stat("Three Pointers Made O/U") == "3-Pointers Made"  # DK
    assert canonical_stat("Made Threes") == "3-Pointers Made"           # FD


def test_canonical_stat_maps_tennis_vocabulary():
    assert canonical_stat("Games Played") == "Total Games"              # UD tennis
    assert canonical_stat("Player Total Games Won") == "Games Won"      # DK tennis


def test_canonical_stat_leaves_dk_break_points_created_unmapped():
    # DK "Player Total Break Points" is break points CREATED, not WON — mapping
    # it to PP/UD "Break Points Won" would corrupt the consensus, so it must
    # pass through raw (trimmed) rather than landing on a canonical alias.
    assert canonical_stat("Player Total Break Points") == "Player Total Break Points"


def test_canonical_stat_maps_hrrbi_shorthand():
    # DFS boards / Airtable picks log Hits+Runs+RBIs under an "H+R+RBI" shorthand;
    # every variant (spaced, "O/U") must land on the canonical composite name so
    # already-logged picks grade via grade_run_cli's Hits+Runs+RBIs composite.
    assert canonical_stat("H+R+RBI") == "Hits+Runs+RBIs"
    assert canonical_stat("H + R + RBI") == "Hits+Runs+RBIs"
    assert canonical_stat("H+R+RBI O/U") == "Hits+Runs+RBIs"
    # the pre-existing long forms still resolve
    assert canonical_stat("Hits+Runs+RBIs") == "Hits+Runs+RBIs"


def test_canonical_stat_maps_new_mlb_prop_identity_aliases():
    # These two board labels already pass through raw with this casing, but the
    # explicit identity aliases pin the canonical casing against board variants.
    assert canonical_stat("Hitter Fantasy Score") == "Hitter Fantasy Score"
    assert canonical_stat("1st Inning Runs Allowed") == "1st Inning Runs Allowed"
    # casing variants also normalize to the canonical form
    assert canonical_stat("hitter fantasy score") == "Hitter Fantasy Score"
    assert canonical_stat("1ST INNING RUNS ALLOWED") == "1st Inning Runs Allowed"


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


def test_dedupe_collapses_same_line_across_books():
    props = [
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "PrizePicks"),
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "Underdog"),
    ]
    out = dedupe_props(props)
    assert len(out) == 1
    assert set(out[0]["platforms"]) == {"PrizePicks", "Underdog"}


def test_dedupe_keeps_different_lines():
    props = [
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "PrizePicks"),
        normalize_prop("Hunter Brown", "Strikeouts", 7.5, "Underdog"),
    ]
    assert len(dedupe_props(props)) == 2


def test_lines_by_player_stat_groups_across_books():
    props = [
        normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks"),
        normalize_prop("Tarik Skubal", "Strikeouts", 7.0, "Underdog"),
    ]
    grouped = lines_by_player_stat(props)
    entry = grouped[("Tarik Skubal", "Strikeouts")]
    assert {e["platform"] for e in entry} == {"PrizePicks", "Underdog"}
    assert {e["line"] for e in entry} == {6.5, 7.0}


def test_esports_and_soccer_aliases():
    assert canonical_stat("MAPS 1-2 Kills") == "Kills (Maps 1-2)"
    assert canonical_stat("kills on maps 1-2") == "Kills (Maps 1-2)"
    assert canonical_stat("Shots On Goal") == "Shots On Target"
    assert canonical_stat("passes") == "Passes Attempted"
    assert canonical_stat("Goalie Saves") == "Goalkeeper Saves"
    assert canonical_stat("assists") == "Assists"   # unchanged WNBA mapping


def test_esports_maps_separator_plus_sign_normalizes_to_hyphen():
    # Underdog's LIVE display_stat for two-map esports props uses a "+" in the map
    # range ("Kills on Maps 1+2"), not the hyphen the aliases above are keyed on
    # ("kills on maps 1-2"). Confirmed via CS2/LoL recon 2026-07-14 -- every
    # Maps-1-2 prop was silently dropped (fell through as an unprojectable raw
    # literal) until canonical_stat normalized the separator before lookup.
    assert canonical_stat("Kills on Maps 1+2") == "Kills (Maps 1-2)"
    assert canonical_stat("Headshots on Maps 1+2") == "Headshots (Maps 1-2)"
    assert canonical_stat("Assists on Maps 1+2") == "Assists (Maps 1-2)"


def test_esports_maps_separator_plus_sign_preserves_letter_plus_combo():
    # The map-range "+" ("1+2") must normalize to a hyphen, but a legitimately
    # different letter-"+"-letter join ("Kills + Assists") is NOT a separator typo
    # and must be left alone -- only a digit-"+"-digit pattern is a map range.
    assert canonical_stat("Kills + Assists on Maps 1+2") == "Kills+Assists (Maps 1-2)"
    assert (canonical_stat("Kills + Assists on Maps 1+2")
            == canonical_stat("Kills + Assists on Maps 1-2"))


def test_esports_maps_separator_normalization_does_not_affect_unrelated_labels():
    # Spot check: a label with no map range and no "+" digit pattern (MLB) is
    # untouched by the new normalization step.
    assert canonical_stat("Total Bases") == "Total Bases"
    # Existing hyphen-keyed esports aliases still resolve after the change.
    assert canonical_stat("MAPS 1-2 Kills") == "Kills (Maps 1-2)"
    assert canonical_stat("kills on maps 1-2") == "Kills (Maps 1-2)"
    assert canonical_stat("Kills on Map 1") == "Kills (Map 1)"


def test_normalize_prop_carries_league():
    # league defaults to None (Feed 2 tags rows downstream) but is populated by
    # Feed 1's per-league scan loop before the dedupe/merge keys read it.
    assert normalize_prop("A", "Hits", 1.5, "PrizePicks")["league"] is None
    assert normalize_prop("A", "Hits", 1.5, "PrizePicks", league="mlb")["league"] == "mlb"


def test_merge_keeps_same_prop_across_leagues():
    # Same player/prop/line/platform in two different leagues is NOT a dup — the
    # league leads the dedupe key so sports never collide.
    a = [normalize_prop("Cross Sport", "Points", 1.5, "PrizePicks", league="mlb")]
    b = [normalize_prop("Cross Sport", "Points", 1.5, "PrizePicks", league="wnba")]
    assert len(merge_boards(a, b)) == 2


def test_dedupe_keeps_same_prop_across_leagues():
    props = [normalize_prop("Cross Sport", "Points", 1.5, "PrizePicks", league="mlb"),
             normalize_prop("Cross Sport", "Points", 1.5, "Underdog", league="wnba")]
    out = dedupe_props(props)
    assert len(out) == 2
    assert {e["league"] for e in out} == {"mlb", "wnba"}


def test_dedupe_collapses_same_league_across_books():
    # Same league + player/prop/line on two books still collapses to one bet.
    props = [normalize_prop("Same League", "Hits", 1.5, "PrizePicks", league="mlb"),
             normalize_prop("Same League", "Hits", 1.5, "Underdog", league="mlb")]
    out = dedupe_props(props)
    assert len(out) == 1
    assert set(out[0]["platforms"]) == {"PrizePicks", "Underdog"}


def test_dedupe_keeps_each_books_odds():
    ud_odds = {"over": {"american": -112, "multiplier": 1.0},
               "under": {"american": -108, "multiplier": 1.0}}
    props = [
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "PrizePicks"),          # no odds
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "Underdog", odds=ud_odds),
    ]
    out = dedupe_props(props)
    assert len(out) == 1
    e = out[0]
    assert set(e["platforms"]) == {"PrizePicks", "Underdog"}
    # Underdog's odds survive even though PrizePicks was seen first
    assert e["odds_by_platform"]["PrizePicks"] is None
    assert e["odds_by_platform"]["Underdog"] == ud_odds
