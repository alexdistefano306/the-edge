"""LoL wired into the Feed-1 scan loop (spec 2026-07-14 §4.4 + §9).

Hermetic: `edge.data.lol`'s live fetchers (`matches`, `fetch_schedule`) are
monkeypatched to canned fixture rows -- no live network, no Cargo/OE/
lolesports calls. `edge/scan.py` imports the SUBMODULE itself
(`from edge.data import lol as lol_data`), not bare names, so patching
attributes on `edge.data.lol` (the same module object, however it's aliased)
is exactly what the real `make_lol_enricher` closures resolve at call time.

This drives the REAL LoL enricher (`edge.scan._enricher_for("lol", ...)` /
`make_lol_enricher`) against `PROJECTORS['lol']` -- not a stubbed one -- so the
numeric output (populated mu/prob_over, cal_p=None, the neutral-series-price
data_gap, the unknown-role skip) must come out of the real wiring this task
adds."""
import edge.data.lol as lol_data
import edge.scan as scan
from edge.board import build_board
from edge.sources import canonical_stat, dedupe_props, normalize_prop


def _prop(player, prop_type, line, platform, **kw):
    p = normalize_prop(player, prop_type, line, platform, **kw)
    p["league"] = "lol"
    return p


def _row(player, team, opponent, role, kills, assists, team_kills, winner,
         game_id, match_id, date, game_number, deaths=0, cs=200,
         gamelength_min=30.0, tournament="LCK", patch="14.13",
         team1_kills=None, team2_kills=None, side="Blue"):
    return {
        "player": player, "team": team, "opponent": opponent, "role": role,
        "side": side, "kills": kills, "deaths": deaths, "assists": assists,
        "cs": cs, "team_kills": team_kills, "game_id": game_id,
        "match_id": match_id, "date": date, "tournament": tournament,
        "gamelength_min": gamelength_min, "team1_kills": team1_kills,
        "team2_kills": team2_kills, "winner": winner, "patch": patch,
        "game_number": game_number,
    }


_UD_ODDS = {"over": {"american": -115, "multiplier": 0.87},
            "under": {"american": -105, "multiplier": 0.95}}

# ---- fixture historical rows (stand in for edge.data.lol.matches()) --------
# Mid Star -- Team Alpha, 4 historical maps across 2 series: 3 wins, 1 loss.
FAKE_ROWS = [
    _row("Mid Star", "Team Alpha", "Team Beta", "Mid", kills=6, assists=4,
         team_kills=20, winner="Team Alpha", game_id="G1", match_id="M1",
         date="2026-06-01", game_number=1, team1_kills=20, team2_kills=10),
    _row("Mid Star", "Team Alpha", "Team Beta", "Mid", kills=5, assists=5,
         team_kills=18, winner="Team Alpha", game_id="G2", match_id="M1",
         date="2026-06-01", game_number=2, team1_kills=18, team2_kills=12),
    _row("Mid Star", "Team Alpha", "Team Gamma", "Mid", kills=4, assists=3,
         team_kills=15, winner="Team Gamma", game_id="G3", match_id="M2",
         date="2026-06-08", game_number=1, team1_kills=8, team2_kills=15),
    _row("Mid Star", "Team Alpha", "Team Gamma", "Mid", kills=7, assists=6,
         team_kills=22, winner="Team Alpha", game_id="G4", match_id="M2",
         date="2026-06-08", game_number=2, team1_kills=22, team2_kills=14),
    # Support Ace -- Team Alpha, same two G1/G2 maps (team_kills must dedupe by
    # game_id, not double-count once per rostered player).
    _row("Support Ace", "Team Alpha", "Team Beta", "Support", kills=1,
         assists=12, team_kills=20, winner="Team Alpha", game_id="G1",
         match_id="M1", date="2026-06-01", game_number=1),
    _row("Support Ace", "Team Alpha", "Team Beta", "Support", kills=0,
         assists=14, team_kills=18, winner="Team Alpha", game_id="G2",
         match_id="M1", date="2026-06-01", game_number=2),
    # Unknown Role Guy -- Team Beta, role never normalizes (coach/staff entry).
    _row("Unknown Role Guy", "Team Beta", "Team Alpha", "Coach", kills=0,
         assists=0, team_kills=10, winner="Team Alpha", game_id="G1",
         match_id="M1", date="2026-06-01", game_number=1),
]


def _fake_matches_fn(since, source="cargo"):
    return [dict(r) for r in FAKE_ROWS]


def _fake_schedule_fn(league_id=None):
    return {"100001": {"best_of": 3, "is_bestof": True}}


def _patch_lol_fetchers(monkeypatch):
    monkeypatch.setattr(lol_data, "matches", _fake_matches_fn)
    monkeypatch.setattr(lol_data, "fetch_schedule", _fake_schedule_fn)


MID_KILLS_MAP1 = _prop("Mid Star", "Kills (Map 1)", 4.5, "Underdog",
                        team="Team Alpha", opponent="Team Gamma", odds=_UD_ODDS)
MID_KILLS_MAPS12 = _prop("Mid Star", "Kills (Maps 1-2)", 8.5, "Underdog",
                          team="Team Alpha", opponent="Team Gamma", odds=_UD_ODDS)
SUPPORT_ASSISTS = _prop("Support Ace", "Assists (Maps 1-2)", 20.5, "Underdog",
                         team="Team Alpha", opponent="Team Beta", odds=_UD_ODDS)
UNKNOWN_ROLE_PROP = _prop("Unknown Role Guy", "Kills (Map 1)", 3.5, "Underdog",
                           team="Team Beta", opponent="Team Alpha", odds=_UD_ODDS)
NO_HISTORY_PROP = _prop("Never Seen Player", "Kills (Map 1)", 3.5, "Underdog",
                         team="Team Beta", opponent="Team Alpha", odds=_UD_ODDS)


# ---- the real LoL enricher, exercised directly ------------------------------


def test_lol_enrich_returns_real_projection_with_no_calibrator(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    result = enrich(MID_KILLS_MAP1)
    assert "projection" in result
    proj = result["projection"]
    assert isinstance(proj["mu"], float) and proj["mu"] > 0.0
    assert 0.0 <= proj["prob_over"] <= 1.0
    assert proj["cal_p"] is None   # no LoL calibrator this slice


def test_lol_enrich_prices_kills_maps_1_2(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    result = enrich(MID_KILLS_MAPS12)
    assert "projection" in result
    assert result["projection"]["mu"] > 0.0


def test_lol_enrich_prices_assists_maps_1_2(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    result = enrich(SUPPORT_ASSISTS)
    assert "projection" in result
    assert result["projection"]["mu"] > 0.0


def test_lol_no_series_price_runs_neutral_and_flags_data_gap(monkeypatch):
    """v1 limitation: no series-moneyline source is wired into scan, so
    series_p is always None and the projector's own p_win_map resolution
    falls back to its neutral 0.5 (a flat per-map kill environment) with its
    own data_gap -- merged straight through into this enricher's result."""
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    result = enrich(MID_KILLS_MAP1)
    assert any("series" in g.lower() for g in result["data_gaps"])


def test_lol_team_kpw_kpl_computed_from_deduped_team_history(monkeypatch):
    """Team Alpha's 4 unique maps (deduped by game_id, not once per rostered
    player): G1=20 (win), G2=18 (win), G3=15 (loss), G4=22 (win) ->
    KPW=(20+18+22)/3=20.0, KPL=15.0, team_maps=4."""
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    result = enrich(MID_KILLS_MAP1)
    assert result["inputs"]["team_maps"] == 4
    assert result["conditions"]["team_KPW"] == 20.0
    assert result["conditions"]["team_KPL"] == 15.0


def test_lol_unknown_role_player_skips(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    assert enrich(UNKNOWN_ROLE_PROP) == {"skip_reason": "unknown_role"}


def test_lol_no_history_player_skips(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    assert enrich(NO_HISTORY_PROP) == {"skip_reason": "insufficient_history"}


def test_lol_not_projectable_prop_skips(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    unprojectable = _prop("Mid Star", "Deaths (Maps 1-2)", 3.5, "Underdog",
                          team="Team Alpha")
    assert enrich(unprojectable) == {"skip_reason": "not_projectable"}


# ---- board assembly: league tag + clean projection shape --------------------


def test_lol_board_entries_carry_league_and_merged_data_gaps(monkeypatch):
    _patch_lol_fetchers(monkeypatch)
    enrich = scan._enricher_for("lol", None)
    props = dedupe_props([MID_KILLS_MAP1, MID_KILLS_MAPS12, SUPPORT_ASSISTS])
    entries = build_board(props, enrich, top_n=5)
    projectable = [e for e in entries if e["projectable"]]
    assert len(projectable) == 3
    for e in projectable:
        assert e["league"] == "lol"
        assert e["projection"]["cal_p"] is None
        assert "data_gaps" not in e["projection"]   # popped before storing
        assert isinstance(e["data_gaps"], list) and e["data_gaps"]
        assert any("series" in g.lower() for g in e["data_gaps"])


# ---- sources.py: the Kills (Map 1) alias + existing esports aliases --------


def test_canonical_stat_kills_on_map_1():
    assert canonical_stat("kills on map 1") == "Kills (Map 1)"


def test_canonical_stat_existing_maps12_aliases_match_projectable():
    from edge.projection.registry import get_projector
    projectable = get_projector("lol").projectable
    assert canonical_stat("kills on maps 1-2") in projectable
    assert canonical_stat("assists on maps 1-2") in projectable
    assert canonical_stat("kills on map 1") in projectable


# ---- leagues.py: ud_sport_id wired, enabled stays False ---------------------


def test_leagues_lol_ud_sport_id_wired_and_still_disabled():
    from edge.leagues import LEAGUES
    assert LEAGUES["lol"]["ud_sport_id"] == "LOL"
    assert LEAGUES["lol"]["enabled"] is False
    assert LEAGUES["lol"]["pp_league_id"] is None
