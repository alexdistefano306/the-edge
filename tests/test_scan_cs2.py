"""CS2 wired into the Feed-1 scan loop (spec 2026-07-14 §7 — the exact CS2
analogue of tests/test_scan_lol.py / LoL's `830f89b` wiring).

Hermetic: `edge.data.cs2`'s live fetcher (`matches`) is monkeypatched to canned
fixture rows shaped exactly like `join_match_players`'s normalized output — no
live network, no bo3.gg calls. `edge/scan.py` imports the SUBMODULE itself
(`from edge.data import cs2 as cs2_data`), not a bare name, so patching
attributes on `edge.data.cs2` (the same module object, however it's aliased) is
exactly what the real `make_cs2_enricher` closures resolve at call time.

This drives the REAL CS2 enricher (`edge.scan._enricher_for("cs2", ...)` /
`make_cs2_enricher`) against `PROJECTORS['cs2']` -- not a stubbed one -- so the
numeric output (populated mu/prob_over, cal_p=None, the neutral-series-price +
neutral-role data_gaps, the pooled KPR/hs_share) must come out of the real
wiring this task adds."""
from datetime import date

import edge.data.cs2 as cs2_data
import edge.scan as scan
from edge.board import build_board
from edge.sources import dedupe_props, normalize_prop


def _prop(player, prop_type, line, platform, **kw):
    p = normalize_prop(player, prop_type, line, platform, **kw)
    p["league"] = "cs2"
    return p


def _row(player, team, opponent, kills, headshots, rounds_count, game_id,
         match_id, date_str, game_number, deaths=10, assists=3, win=1,
         map_name="de_mirage", tournament=100, bo_type=3):
    return {
        "player": player, "team": team, "opponent": opponent,
        "kills": kills, "deaths": deaths, "assists": assists,
        "headshots": headshots, "win": win, "game_id": game_id,
        "match_id": match_id, "date": date_str, "game_number": game_number,
        "rounds_count": rounds_count, "map_name": map_name,
        "tournament": tournament, "game_version": 2, "bo_type": bo_type,
    }


_UD_ODDS = {"over": {"american": -115, "multiplier": 0.87},
            "under": {"american": -105, "multiplier": 0.95}}

# ---- fixture historical rows (stand in for edge.data.cs2.matches()) --------
# device -- Astralis, 3 historical maps across 2 series.
# kills: 20 + 18 + 22 = 60; rounds: 24 + 26 + 22 = 72 -> KPR_obs = 60/72
# headshots: 10 + 8 + 12 = 30 -> hs_obs = 30/60 = 0.5
FAKE_ROWS = [
    _row("device", "Astralis", "NAVI", kills=20, headshots=10, rounds_count=24,
         game_id="g1", match_id="m1", date_str="2026-06-01", game_number=1),
    _row("device", "Astralis", "NAVI", kills=18, headshots=8, rounds_count=26,
         game_id="g2", match_id="m1", date_str="2026-06-01", game_number=2),
    _row("device", "Astralis", "Vitality", kills=22, headshots=12, rounds_count=22,
         game_id="g3", match_id="m2", date_str="2026-06-08", game_number=1),
]


def _fake_matches_fn(since):
    return [dict(r) for r in FAKE_ROWS]


def _patch_cs2_fetchers(monkeypatch):
    monkeypatch.setattr(cs2_data, "matches", _fake_matches_fn)


DEVICE_KILLS_MAP1 = _prop("device", "Kills (Map 1)", 20.5, "Underdog",
                          team="Astralis", opponent="NAVI", odds=_UD_ODDS)
DEVICE_KILLS_MAPS12 = _prop("device", "Kills (Maps 1-2)", 39.5, "Underdog",
                            team="Astralis", opponent="NAVI", odds=_UD_ODDS)
DEVICE_HS_MAPS12 = _prop("device", "Headshots (Maps 1-2)", 18.5, "Underdog",
                         team="Astralis", opponent="NAVI", odds=_UD_ODDS)
NO_HISTORY_PROP = _prop("Never Seen Player", "Kills (Map 1)", 15.5, "Underdog",
                        team="Astralis", opponent="NAVI")


# ---- the real CS2 enricher, exercised directly ------------------------------


def test_cs2_enrich_returns_real_projection_with_no_calibrator(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    result = enrich(DEVICE_KILLS_MAP1)
    assert "projection" in result
    proj = result["projection"]
    assert isinstance(proj["mu"], float) and proj["mu"] > 0.0
    assert 0.0 <= proj["prob_over"] <= 1.0
    assert proj["cal_p"] is None   # no CS2 calibrator this slice


def test_cs2_enrich_prices_kills_maps_1_2(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    result = enrich(DEVICE_KILLS_MAPS12)
    assert "projection" in result
    assert result["projection"]["mu"] > 0.0


def test_cs2_enrich_prices_headshots_maps_1_2(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    result = enrich(DEVICE_HS_MAPS12)
    assert "projection" in result
    assert result["projection"]["mu"] > 0.0


def test_cs2_role_and_series_neutral_data_gaps_flagged(monkeypatch):
    """v1 limitations mirroring LoL exactly: bo3.gg carries no role field, so
    role is always None (neutral KPR/HS prior), and no series-moneyline source
    is wired into scan, so series_p is always None (neutral W_map=0.5). Both
    must show up as data_gaps."""
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    result = enrich(DEVICE_KILLS_MAP1)
    gaps_lower = [g.lower() for g in result["data_gaps"]]
    assert any("role" in g for g in gaps_lower)
    assert any("series" in g for g in gaps_lower)


def test_cs2_kpr_and_hs_share_pooled_from_history(monkeypatch):
    """KPR = Sum(kills)/Sum(rounds), hs_share = Sum(headshots)/Sum(kills) --
    POOLED sums across the player's historical maps, never a mean of per-map
    ratios (that's LoL's kill-SHARE discipline, a different rate family)."""
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    result = enrich(DEVICE_KILLS_MAP1)
    assert result["inputs"]["n_maps"] == 3
    assert result["inputs"]["player_rounds"] == 72
    assert result["inputs"]["kpr_obs"] == round(60 / 72, 4)
    assert result["inputs"]["hs_obs"] == 0.5
    assert result["inputs"]["best_of"] == 3


def test_cs2_kpr_excludes_rows_missing_rounds_from_both_num_and_denom(monkeypatch):
    """A finished map with kills present but rounds_count None/0 (a provisional
    bo3 case the data layer tolerates) must be excluded from BOTH the kills
    numerator and the rounds denominator -- summing its kills alone into
    total_kills while leaving it out of total_rounds would INFLATE
    player_kpr_obs (pre-merge audit FIX C)."""
    def _fake_rows(since):
        return [
            _row("gapmap", "Astralis", "NAVI", kills=20, headshots=10,
                 rounds_count=24, game_id="ga", match_id="ma",
                 date_str="2026-06-01", game_number=1),
            _row("gapmap", "Astralis", "NAVI", kills=18, headshots=9,
                 rounds_count=None, game_id="gb", match_id="ma",
                 date_str="2026-06-01", game_number=2),
        ]
    monkeypatch.setattr(cs2_data, "matches", _fake_rows)
    enrich = scan._enricher_for("cs2", None)
    prop = _prop("gapmap", "Kills (Map 1)", 15.5, "Underdog",
                 team="Astralis", opponent="NAVI")
    result = enrich(prop)
    # map B (kills=18, rounds_count=None) excluded from BOTH sums: KPR must be
    # 20/24, NOT (20+18)/24 = 38/24.
    assert result["inputs"]["player_rounds"] == 24
    assert result["inputs"]["kpr_obs"] == round(20 / 24, 4)


def test_cs2_kpr_none_and_neutral_gap_when_every_map_missing_rounds(monkeypatch):
    """If every historical map is missing rounds_count, zero usable rounds
    remain -> player_kpr_obs must be None (never a division against a bogus
    denominator), so the projector's own "no player KPR -> neutral prior"
    data_gap correctly fires."""
    def _fake_rows(since):
        return [
            _row("norounds", "Astralis", "NAVI", kills=20, headshots=10,
                 rounds_count=None, game_id="gc", match_id="mc",
                 date_str="2026-06-01", game_number=1),
        ]
    monkeypatch.setattr(cs2_data, "matches", _fake_rows)
    enrich = scan._enricher_for("cs2", None)
    prop = _prop("norounds", "Kills (Map 1)", 15.5, "Underdog",
                 team="Astralis", opponent="NAVI")
    result = enrich(prop)
    assert result["inputs"]["player_rounds"] == 0
    assert result["inputs"]["kpr_obs"] is None
    gaps_lower = [g.lower() for g in result["data_gaps"]]
    assert any("kpr" in g for g in gaps_lower)


def test_cs2_no_history_player_skips(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    assert enrich(NO_HISTORY_PROP) == {"skip_reason": "insufficient_history"}


def test_cs2_not_projectable_prop_skips(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    unprojectable = _prop("device", "Deaths (Maps 1-2)", 10.5, "Underdog",
                          team="Astralis")
    assert enrich(unprojectable) == {"skip_reason": "not_projectable"}


# ---- board assembly: league tag + clean projection shape --------------------


def test_cs2_board_entries_carry_league_and_merged_data_gaps(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    enrich = scan._enricher_for("cs2", None)
    props = dedupe_props([DEVICE_KILLS_MAP1, DEVICE_KILLS_MAPS12, DEVICE_HS_MAPS12])
    entries = build_board(props, enrich, top_n=5)
    projectable = [e for e in entries if e["projectable"]]
    assert len(projectable) == 3
    for e in projectable:
        assert e["league"] == "cs2"
        assert e["projection"]["cal_p"] is None
        assert "data_gaps" not in e["projection"]   # popped before storing
        assert isinstance(e["data_gaps"], list) and e["data_gaps"]
        gaps_lower = [g.lower() for g in e["data_gaps"]]
        assert any("role" in g for g in gaps_lower)
        assert any("series" in g for g in gaps_lower)


# ---- scan.py wiring: enricher dispatch + Feed-1 selection -------------------


def test_enricher_for_cs2_returns_a_callable(monkeypatch):
    _patch_cs2_fetchers(monkeypatch)
    assert callable(scan._enricher_for("cs2", None))


def test_feed1_selection_includes_cs2():
    selected = {key for key, _ in scan._feed1_leagues(today=date(2026, 7, 14))}
    assert "cs2" in selected
    from edge.leagues import LEAGUES
    assert LEAGUES["cs2"]["enabled"] is False   # selected for Feed 1, off for Feed 2


def test_collect_props_cs2_is_underdog_only(monkeypatch):
    """CS2 has pp_league_id=None -> PrizePicks is skipped entirely (Underdog-
    only), and Underdog is called with sport_id='CS' (confirmed live 2026-07-14
    UD capture)."""
    calls = {"pp_count": 0}

    def fake_pp(**kwargs):
        calls["pp_count"] += 1
        return []

    def fake_ud(**kwargs):
        calls["ud"] = kwargs
        return [normalize_prop("device", "Kills (Maps 1-2)", 39.5, "Underdog")]

    monkeypatch.setattr(scan.prizepicks, "fetch_board", fake_pp)
    monkeypatch.setattr(scan.underdog, "fetch_board", fake_ud)

    from edge.leagues import LEAGUES
    props = scan.collect_props("cs2", LEAGUES["cs2"])

    assert calls["ud"]["sport_id"] == "CS"
    assert calls["pp_count"] == 0   # PrizePicks never called for CS2
    assert props and all(p["league"] == "cs2" for p in props)


# ---- leagues.py: ud_sport_id wired, enabled stays False ---------------------


def test_leagues_cs2_ud_sport_id_wired_and_still_disabled():
    from edge.leagues import LEAGUES
    assert LEAGUES["cs2"]["ud_sport_id"] == "CS"
    assert LEAGUES["cs2"]["enabled"] is False
    assert LEAGUES["cs2"]["pp_league_id"] is None
