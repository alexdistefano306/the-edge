"""Feed-1 sourcing + selection are league-aware (LoL slice §3a P1 + P2 —
the shared foundation fix that also retroactively fixes WNBA production
sourcing).

P1 — `scan.collect_props(league, cfg)` threads the league's own source ids from
`cfg` into the DFS fetchers (`underdog.fetch_board(sport_id=...)`,
`prizepicks.fetch_board(league_id=...)`), only calling a fetcher when its id is
truthy (LoL has `pp_league_id=None` -> Underdog-only). MLB keeps both fetchers
with its current ids, so its result is unchanged (the byte-identical guard lives
in test_scan_golden_mlb.py).

P2 — Feed-1's league selection (`scan._feed1_leagues`) gates on *projector
presence* + `in_season`, INDEPENDENT of the Feed-2 `leagues.enabled` flag. A
league can run in Feed 1 with a projector while `leagues.<key>.enabled` stays
False (so Feed 2 / ev_run_cli / resharpen are untouched).

Hermetic: the DFS fetchers are monkeypatched (no live network). scan.py imports
the adapter modules by name (`from edge.data import prizepicks, underdog`), so
patching `scan.prizepicks.fetch_board` / `scan.underdog.fetch_board` is exactly
what `collect_props` resolves at call time.
"""
from datetime import date

import edge.projection.registry as registry
import edge.scan as scan
from edge.leagues import LEAGUES
from edge.sources import normalize_prop


# ---- P1: league-aware collect_props ----------------------------------------


def test_collect_props_mlb_calls_both_fetchers_with_mlb_ids(monkeypatch):
    """MLB threads its own ids (pp_league_id='2', ud_sport_id='MLB',
    mlb_team_names=True) — the same calls the pre-refactor code made, so MLB's
    sourced props are unchanged."""
    calls = {}

    def fake_pp(**kwargs):
        calls["pp"] = kwargs
        return [normalize_prop("Tarik Skubal", "Strikeouts", 6.5, "PrizePicks")]

    def fake_ud(**kwargs):
        calls["ud"] = kwargs
        return [normalize_prop("Aaron Judge", "Hits", 1.5, "Underdog")]

    monkeypatch.setattr(scan.prizepicks, "fetch_board", fake_pp)
    monkeypatch.setattr(scan.underdog, "fetch_board", fake_ud)

    props = scan.collect_props("mlb", LEAGUES["mlb"])

    assert calls["pp"] == {"league_id": "2", "standard_only": True, "mlb_team_names": True}
    assert calls["ud"] == {"sport_id": "MLB", "mlb_team_names": True}
    assert {p["player"] for p in props} == {"Tarik Skubal", "Aaron Judge"}
    assert all(p["league"] == "mlb" for p in props)


def test_collect_props_wnba_sources_wnba_props(monkeypatch):
    """The gap this fix closes: `collect_props('wnba', cfg)` must source WNBA
    props (sport_id='WNBA'), not MLB defaults. mlb_team_names is False so the
    MLB full_name table can't mangle WNBA abbreviations."""
    calls = {}

    def fake_pp(**kwargs):
        calls["pp"] = kwargs
        return [normalize_prop("A'ja Wilson", "Points", 22.5, "PrizePicks")]

    def fake_ud(**kwargs):
        calls["ud"] = kwargs
        return [normalize_prop("Caitlin Clark", "Assists", 7.5, "Underdog")]

    monkeypatch.setattr(scan.prizepicks, "fetch_board", fake_pp)
    monkeypatch.setattr(scan.underdog, "fetch_board", fake_ud)

    props = scan.collect_props("wnba", LEAGUES["wnba"])

    assert calls["ud"]["sport_id"] == "WNBA"
    assert calls["ud"]["mlb_team_names"] is False
    assert calls["pp"]["league_id"] == "3"
    assert calls["pp"]["mlb_team_names"] is False
    assert {p["player"] for p in props} == {"A'ja Wilson", "Caitlin Clark"}
    assert all(p["league"] == "wnba" for p in props)


def test_collect_props_lol_is_underdog_only(monkeypatch):
    """LoL has pp_league_id=None -> PrizePicks is skipped entirely (Underdog-only),
    and Underdog is called with sport_id='LOL'."""
    calls = {"pp_count": 0}

    def fake_pp(**kwargs):
        calls["pp_count"] += 1
        return []

    def fake_ud(**kwargs):
        calls["ud"] = kwargs
        return [normalize_prop("Faker", "Kills (Maps 1-2)", 4.5, "Underdog")]

    monkeypatch.setattr(scan.prizepicks, "fetch_board", fake_pp)
    monkeypatch.setattr(scan.underdog, "fetch_board", fake_ud)

    cfg_lol = {"ud_sport_id": "LOL", "pp_league_id": None, "mlb_team_names": False}
    props = scan.collect_props("lol", cfg_lol)

    assert calls["ud"]["sport_id"] == "LOL"
    assert calls["pp_count"] == 0   # PrizePicks never called for LoL
    assert props and all(p["league"] == "lol" for p in props)


# ---- P2: Feed-1 selection gates on projector presence, not `enabled` --------


def test_feed1_selection_includes_projector_league_even_when_disabled(monkeypatch):
    """A league with a registered projector runs in Feed 1 while its
    leagues.enabled stays False (so Feed 2 is untouched). MLB + WNBA (enabled +
    projector) are still selected; tennis (enabled AND, as of T5, projector-backed)
    is now selected too."""
    dummy = registry.Projector(classify=lambda pt: "x", project=lambda p, s: None,
                               projectable=frozenset(), stat_key={})
    monkeypatch.setitem(registry.PROJECTORS, "lol", dummy)

    selected = {key for key, _ in scan._feed1_leagues(today=date(2026, 7, 14))}

    # LoL is selected despite being disabled for Feed 2.
    assert LEAGUES["lol"]["enabled"] is False
    assert "lol" in selected
    # The already-shipped leagues are unaffected.
    assert "mlb" in selected and "wnba" in selected
    # tennis now has a Feed-1 projector (T5) -> selected (enabled + projector).
    assert "tennis" in selected


def test_feed1_selection_is_projector_present_in_season_leagues():
    """Sanity: Feed-1 selection is exactly the leagues that have a registered
    projector AND are in season, in LEAGUES' declared order. As of the tennis
    slice (T5) that is mlb, wnba, tennis, cs2, AND lol — each has a real numeric
    projector and is in-season on this date. cs2/lol are selected for Feed 1 even
    though their Feed-2 `enabled` flags stay False (spec §3a P2); tennis is both
    enabled (Feed 2) and projector-backed (Feed 1) as of this slice."""
    selected = [key for key, _ in scan._feed1_leagues(today=date(2026, 7, 14))]
    assert selected == ["mlb", "wnba", "tennis", "cs2", "lol"]
    assert LEAGUES["tennis"]["enabled"] is True   # Feed 2 enabled + Feed 1 projector
    assert LEAGUES["lol"]["enabled"] is False   # selected for Feed 1, off for Feed 2
    assert LEAGUES["cs2"]["enabled"] is False   # selected for Feed 1, off for Feed 2


# ---- registry bet-target apps ride collect_props (focus-area ingestion) -----


def test_collect_props_merges_app_sources_and_tags_league(monkeypatch):
    monkeypatch.setattr(scan.prizepicks, "fetch_board", lambda **k: [
        normalize_prop("A'ja Wilson", "Points", 22.5, "PrizePicks")])
    monkeypatch.setattr(scan.underdog, "fetch_board", lambda **k: [])

    seen = {}

    def fake_parse(payload, league, cfg):
        seen["args"] = (payload, league, cfg["mlb_team_names"])
        return [normalize_prop("A'ja Wilson", "Points", 21.5, "parlayplay",
                               odds={"over": {"american": -110, "multiplier": None},
                                     "under": {"american": -120, "multiplier": None}})]

    app_sources = [{"name": "parlayplay", "payload": {"players": []}, "parse_fn": fake_parse}]
    props = scan.collect_props("wnba", LEAGUES["wnba"], app_sources)

    assert seen["args"] == ({"players": []}, "wnba", False)
    assert {(p["platform"], p["line"]) for p in props} == {("PrizePicks", 22.5),
                                                           ("parlayplay", 21.5)}
    assert all(p["league"] == "wnba" for p in props)


def test_collect_props_app_failure_is_skipped_not_fatal(monkeypatch):
    monkeypatch.setattr(scan.prizepicks, "fetch_board", lambda **k: [
        normalize_prop("A'ja Wilson", "Points", 22.5, "PrizePicks")])
    monkeypatch.setattr(scan.underdog, "fetch_board", lambda **k: [])

    def boom(payload, league, cfg):
        raise RuntimeError("app drifted")

    app_sources = [{"name": "rebet", "payload": True, "parse_fn": boom}]
    props = scan.collect_props("wnba", LEAGUES["wnba"], app_sources)
    assert {p["platform"] for p in props} == {"PrizePicks"}   # loud skip, not a crash


def test_fetch_app_payloads_keeps_live_payloads_and_drops_dead_ones():
    fetchers = [
        {"name": "parlayplay", "payload_fn": lambda: {"players": [1]},
         "parse_fn": lambda payload, key, cfg: []},
        {"name": "rebet", "payload_fn": lambda: True,   # sentinel: per-league fetch
         "parse_fn": lambda payload, key, cfg: []},
        {"name": "deadapp", "payload_fn": lambda: (_ for _ in ()).throw(RuntimeError("403")),
         "parse_fn": lambda payload, key, cfg: []},
    ]
    sources = scan.fetch_app_payloads(fetchers)
    assert [s["name"] for s in sources] == ["parlayplay", "rebet"]
    assert sources[0]["payload"] == {"players": [1]}
    assert sources[1]["payload"] is True


def test_fetch_app_payloads_defaults_to_feed2_cloud_registry(monkeypatch):
    """The canonical fetcher list is Feed 2's CLOUD_APP_FETCHERS (never the
    local_only superset unless EDGE_SCAN_LOCAL_APPS=1) — monkeypatch each cloud
    app's payload_fn to prove the default path resolves them, hermetically."""
    import edge.ev_run_cli as ev_run_cli
    monkeypatch.delenv("EDGE_SCAN_LOCAL_APPS", raising=False)
    monkeypatch.setattr(ev_run_cli._parlayplay, "fetch_offering",
                        lambda: {"players": []})
    sources = scan.fetch_app_payloads()
    names = [s["name"] for s in sources]
    assert names == [f["name"] for f in ev_run_cli.CLOUD_APP_FETCHERS]
    assert "onyxodds" not in names   # local_only never rides the CI default
