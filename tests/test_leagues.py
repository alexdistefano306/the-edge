from datetime import date

from edge.leagues import LEAGUES, in_season, active_leagues


def test_active_leagues_on_2026_07_11_is_mlb_wnba_tennis_in_order():
    keys = [key for key, _ in active_leagues(date(2026, 7, 11))]
    assert keys == ["mlb", "wnba", "tennis"]


def test_active_leagues_excludes_disabled_fall_sports():
    keys = {key for key, _ in active_leagues(date(2026, 7, 11))}
    assert "nfl" not in keys
    assert "nba" not in keys
    assert "nhl" not in keys


def test_in_season_wraps_year_end_for_nfl():
    nfl = LEAGUES["nfl"]
    assert in_season(nfl, date(2027, 1, 10)) is True
    assert in_season(nfl, date(2026, 7, 11)) is False


def test_disabled_league_never_active_even_in_season_window():
    # NFL's window covers 2027-01-10 (in_season is True there), but the league
    # is enabled=False, so it must never surface from active_leagues.
    nfl = LEAGUES["nfl"]
    assert in_season(nfl, date(2027, 1, 10)) is True
    keys = [key for key, _ in active_leagues(date(2027, 1, 10))]
    assert "nfl" not in keys


def test_new_sport_entries_are_prewired_disabled():
    from edge.leagues import LEAGUES, in_season
    from datetime import date
    for key in ("cs2", "lol", "soccer"):
        cfg = LEAGUES[key]
        assert cfg["enabled"] is False          # grading-source gate (spec)
        assert in_season(cfg, date(2026, 7, 12))  # year-round seasons
        assert cfg["mlb_team_names"] is False
