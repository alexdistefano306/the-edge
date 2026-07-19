"""WNBA wired into the Feed-1 scan loop (plan Task W4, spec §5 + §4.1.2/4.1.6).

Hermetic: `edge.data.wnba`'s live fetchers (season_to_date_rates,
fetch_game_lines, fetch_injuries) are monkeypatched to canned fixture data.
`edge/scan.py` imports them by bare name (`from edge.data.wnba import ...`), so
patching those same names on the `edge.scan` module is exactly what the real
`make_wnba_enricher` closures resolve at call time — no live network.

This drives the REAL WNBA enricher (`edge.scan._enricher_for("wnba", ...)` /
`make_wnba_enricher`), not a fully-stubbed one — unlike test_scan_golden_mlb.py
(which stubs `enrich` entirely because MLB's chain is already covered
elsewhere), the numeric output here (populated mu/prob_over, cal_p=None, the
missing-game-line neutral+data_gap behavior) must come out of the real
PROJECTORS['wnba'].project call, since that IS what this task wires up."""
import edge.scan as scan
from edge.board import build_board, board_envelope
from edge.data.wnba import reduce_season_games
from edge.sources import normalize_prop, dedupe_props


def _prop(player, prop_type, line, platform, **kw):
    p = normalize_prop(player, prop_type, line, platform, **kw)
    p["league"] = "wnba"
    return p


def _rates(games=10, minutes_played=300.0):
    # Same shape as test_projection_wnba.py's fixture rates -- a real player
    # with a clean 10-game sample.
    return {
        "points": {"count": 200, "minutes_played": minutes_played, "games": games},
        "rebounds": {"count": 80, "minutes_played": minutes_played, "games": games},
        "assists": {"count": 50, "minutes_played": minutes_played, "games": games},
        "threes": {"count": 20, "minutes_played": minutes_played, "games": games},
        "steals": {"count": 12, "minutes_played": minutes_played, "games": games},
        "blocks": {"count": 6, "minutes_played": minutes_played, "games": games},
        "turnovers": {"count": 25, "minutes_played": minutes_played, "games": games},
        "personalFouls": {"count": 20, "minutes_played": minutes_played, "games": games},
    }


_UD_ODDS = {"over": {"american": -115, "multiplier": 0.87},
            "under": {"american": -105, "multiplier": 0.95}}

# ---- fixture data-layer responses (stand in for the live ESPN fetchers) -----
FAKE_RATES = {
    "Aja Star": _rates(),
    "Rookie Bench": reduce_season_games([]),          # zero games sampled
    "No Line Guard": _rates(games=8, minutes_played=200.0),
}
FAKE_LINES = {"Las Vegas Aces": {"implied_team_total": 86.0, "proj_margin": -3.0}}
# "Phoenix Mercury" deliberately absent -> the missing-game-line case.
FAKE_INJURIES = {"Las Vegas Aces": [
    {"player": "Chelsea Gray", "status": "Out", "return_date": None},
    {"player": "Bench Reserve", "status": "Day-To-Day", "return_date": None},
]}


def _season_dict(flat, recent_min_mean=None, recent_games=0):
    """Wrap a flat reduce_season_games() dict in the richer season_to_date_rates
    envelope (reduced `rates` + recent-minutes summary) that scan now consumes.
    Default recent_min_mean=None keeps a fixture player on the season-mean path,
    so the existing scan assertions stay byte-stable (this fixture has no
    per-game list to derive a real recent window from)."""
    sub = next((s for s in flat.values() if s), None)
    games = int((sub or {}).get("games", 0) or 0)
    minutes = float((sub or {}).get("minutes_played", 0.0) or 0.0)
    return {"rates": flat,
            "recent_min_mean": recent_min_mean,
            "recent_games": recent_games,
            "season_min_mean": minutes / games if games else 0.0,
            "games_played": games}


def _fake_rates_fn(player, as_of_date):
    return _season_dict(dict(FAKE_RATES.get(player, reduce_season_games([]))))


def _fake_lines_fn(date):
    return {k: dict(v) for k, v in FAKE_LINES.items()}


def _fake_injuries_fn(as_of_date):
    return {team: [dict(r) for r in rows] for team, rows in FAKE_INJURIES.items()}


def _patch_wnba_fetchers(monkeypatch):
    monkeypatch.setattr(scan, "season_to_date_rates", _fake_rates_fn)
    monkeypatch.setattr(scan, "fetch_game_lines", _fake_lines_fn)
    monkeypatch.setattr(scan, "fetch_injuries", _fake_injuries_fn)


AJA = _prop("Aja Star", "Points", 20.5, "PrizePicks",
            team="Las Vegas Aces", opponent="Seattle Storm")
ROOKIE = _prop("Rookie Bench", "Points", 5.5, "PrizePicks",
               team="Las Vegas Aces", opponent="Seattle Storm")
NO_LINE = _prop("No Line Guard", "Rebounds", 6.5, "Underdog",
                team="Phoenix Mercury", opponent="Dallas Wings", odds=_UD_ODDS)


# ---- the real WNBA enricher, exercised directly -----------------------------


def test_wnba_enrich_returns_real_projection_with_no_calibrator(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    result = enrich(AJA)
    assert "projection" in result
    proj = result["projection"]
    assert isinstance(proj["mu"], float) and proj["mu"] > 0.0
    assert 0.0 <= proj["prob_over"] <= 1.0
    assert proj["cal_p"] is None   # WNBA has no calibrator this slice (Task F3)


def test_wnba_enrich_counts_teammate_out_and_flags_starter_promotion(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    result = enrich(AJA)
    # Chelsea Gray is "Out" on Aja Star's own team; Bench Reserve is only
    # Day-To-Day and must NOT count.
    assert result["inputs"]["teammates_out"] == 1
    assert result["inputs"]["starter_promotion"] is True
    assert result["matchup"]["teammates_out"] == 1


def test_wnba_missing_game_line_runs_neutral_and_flags_data_gap(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    result = enrich(NO_LINE)
    assert "projection" in result
    assert result["inputs"]["team_line_available"] is False
    assert result["conditions"]["implied_team_total"] is None
    assert result["conditions"]["proj_margin"] is None
    # merged straight out of PROJECTORS['wnba'].project's own data_gaps
    assert any("game line" in g.lower() for g in result["data_gaps"])
    # no DRtg feed exists yet either way -> always neutral + flagged
    assert any("drtg" in g.lower() for g in result["data_gaps"])


def test_wnba_insufficient_history_skips(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    assert enrich(ROOKIE) == {"skip_reason": "insufficient_history"}


def test_wnba_not_projectable_prop_skips(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    unprojectable = _prop("Aja Star", "Double Doubles", 0.5, "PrizePicks", team="Las Vegas Aces")
    assert enrich(unprojectable) == {"skip_reason": "not_projectable"}


def test_wnba_enricher_passes_recent_window_through_to_projector(monkeypatch):
    """Wiring guard (Step 4): the enricher must forward recent_min_mean/
    recent_games from season_to_date_rates into the projector. A role-riser
    (recent minutes 28 >> season mean 16) must price a HIGHER mu than the
    identical player with no recent-window signal (recent None -> season path)."""
    flat = _rates(games=15, minutes_played=240.0)   # season mean = 16 min
    monkeypatch.setattr(scan, "fetch_game_lines", _fake_lines_fn)
    monkeypatch.setattr(scan, "fetch_injuries", _fake_injuries_fn)
    prop = _prop("Riser Guard", "Points", 15.5, "PrizePicks",
                 team="Las Vegas Aces", opponent="Seattle Storm")

    monkeypatch.setattr(scan, "season_to_date_rates",
                        lambda p, d: _season_dict(dict(flat), recent_min_mean=28.0,
                                                  recent_games=5))
    mu_recent = scan._enricher_for("wnba", None)(prop)["projection"]["mu"]

    monkeypatch.setattr(scan, "season_to_date_rates",
                        lambda p, d: _season_dict(dict(flat)))   # recent None
    mu_season = scan._enricher_for("wnba", None)(prop)["projection"]["mu"]

    assert mu_recent > mu_season


# ---- board assembly: league tag + clean projection shape --------------------


def test_wnba_board_entries_carry_league_and_merged_data_gaps(monkeypatch):
    _patch_wnba_fetchers(monkeypatch)
    enrich = scan._enricher_for("wnba", None)
    props = dedupe_props([AJA, NO_LINE])
    entries = build_board(props, enrich, top_n=5)
    projectable = [e for e in entries if e["projectable"]]
    assert len(projectable) == 2
    for e in projectable:
        assert e["league"] == "wnba"
        assert e["projection"]["cal_p"] is None
        assert "data_gaps" not in e["projection"]   # popped before storing
        assert isinstance(e["data_gaps"], list) and e["data_gaps"]


# ---- per-league focus quotas (spec §5 N2) ------------------------------------


def _mlb_enrich(prop):
    return {
        "projection": {"mu": 7.0, "prob_over": 0.60, "cal_p": 0.58, "variance_class": "stable"},
        "inputs": {"model": "pitcher_k"}, "recent_form": None, "splits": None,
        "opponent_context": None, "conditions": None, "matchup": None, "data_gaps": [],
    }


def _mlb_prop(player, line):
    p = normalize_prop(player, "Strikeouts", line, "PrizePicks")
    p["league"] = "mlb"
    return p


def test_per_league_focus_quotas_both_leagues_represented(monkeypatch):
    """MLB ranks on cal_p, WNBA on raw prob_over (no calibrator) -- inconsistent
    signals that must never compete for one shared top_n (spec §5 N2). Mirrors
    scan.main's per-league loop: build_board is called once per league with the
    SAME top_n, so each league's own top pick(s) land in_focus regardless of
    how the other league's props would have scored on a pooled ranking."""
    _patch_wnba_fetchers(monkeypatch)
    mlb_props = dedupe_props([_mlb_prop("Ace One", 6.5), _mlb_prop("Ace Two", 7.5)])
    mlb_entries = build_board(mlb_props, _mlb_enrich, top_n=1)

    wnba_enrich = scan._enricher_for("wnba", None)
    wnba_props = dedupe_props([AJA, NO_LINE])
    wnba_entries = build_board(wnba_props, wnba_enrich, top_n=1)

    all_entries = mlb_entries + wnba_entries
    in_focus = [e for e in all_entries if e["in_focus"]]
    assert {e["league"] for e in in_focus} == {"mlb", "wnba"}
    assert sum(1 for e in in_focus if e["league"] == "mlb") == 1
    assert sum(1 for e in in_focus if e["league"] == "wnba") == 1


# ---- board_envelope season: scalar (<=1 league) vs {league: season} dict ----


def test_envelope_season_stays_scalar_for_zero_or_one_league():
    assert scan._envelope_season({}) == scan.SEASON
    assert scan._envelope_season({"mlb": scan.SEASON}) == scan.SEASON


def test_envelope_season_becomes_per_league_dict_for_multi_league():
    seasons = {"mlb": scan.SEASON, "wnba": scan.SEASON}
    assert scan._envelope_season(seasons) == seasons


def test_board_envelope_itself_is_unchanged_pass_through():
    # board_envelope needs NO code change for either shape above -- it stores
    # `season` verbatim, which is exactly what keeps the MLB golden test (a
    # bare int, called directly, never through scan.main()) byte-identical.
    env_scalar = board_envelope([], source_counts={}, season=2026, generated_at="x")
    assert env_scalar["season"] == 2026
    env_dict = board_envelope([], source_counts={}, season={"mlb": 2026, "wnba": 2026},
                              generated_at="x")
    assert env_dict["season"] == {"mlb": 2026, "wnba": 2026}
