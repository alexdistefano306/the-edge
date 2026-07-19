"""ev_run_cli is the CI ev-refresh entrypoint and the home of the shared
multi-league core (build_board). It LOOPS active_leagues() like the local runner,
but DK is MLB-only plain HTTP (edge/data/dk.fetch_dk_props) — Akamai blocks it for
every league in CI, so the other leagues simply run without DK. NO network here:
every fetch is monkeypatched, PP_PACING_S is zeroed, active_leagues is pinned."""
import json

import edge.ev_run_cli as ev_run_cli
from edge.apps import APPS
from edge.clv import pick_key
from edge.leagues import LEAGUES
from edge.sources import normalize_prop

_DK_MLB = [{"book": "dk", "player": "Kevin Gausman", "prop_type": "Strikeouts",
            "line": 6.5, "over_american": -130, "under_american": 100}]
_PIN_ROWS = {
    LEAGUES["mlb"]["pinnacle_league"]: [
        {"book": "pinnacle", "player": "Kevin Gausman", "prop_type": "Strikeouts",
         "line": 6.5, "over_american": -120, "under_american": -105}],
    LEAGUES["wnba"]["pinnacle_league"]: [
        {"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
         "line": 22.5, "over_american": -115, "under_american": -105}],
}
_PP_PROPS = {
    LEAGUES["mlb"]["pp_league_id"]: [normalize_prop("Kevin Gausman", "Strikeouts", 6.5, "PrizePicks")],
    LEAGUES["wnba"]["pp_league_id"]: [normalize_prop("A'ja Wilson", "Points", 22.5, "PrizePicks")],
}


def _dk_mlb_ok():
    return list(_DK_MLB)


def _pinnacle_ok(league):
    return _PIN_ROWS.get(league, [])


def _fanduel_empty(**kw):
    return []


def _pp_ok(league_id, mlb_team_names=True):
    return _PP_PROPS.get(league_id, [])


def _ud_payload_ok():
    return {"sentinel": True}


def _parse_ud_empty(payload, sport_id, mlb_team_names=True):
    return []


def _patch(monkeypatch, *, leagues, dk=_dk_mlb_ok):
    monkeypatch.setattr(ev_run_cli, "PP_PACING_S", 0)
    monkeypatch.setattr(ev_run_cli, "active_leagues",
                        lambda today=None: [(k, LEAGUES[k]) for k in leagues])
    monkeypatch.setattr(ev_run_cli, "fetch_dk_props", dk)
    monkeypatch.setattr(ev_run_cli, "fetch_pinnacle_props", _pinnacle_ok)
    monkeypatch.setattr(ev_run_cli, "fetch_fd_props", _fanduel_empty)
    monkeypatch.setattr(ev_run_cli, "fetch_pp", _pp_ok)
    monkeypatch.setattr(ev_run_cli, "fetch_ud_payload", _ud_payload_ok)
    monkeypatch.setattr(ev_run_cli, "parse_ud", _parse_ud_empty)
    # main() now wires CLOUD_APP_FETCHERS (Plan-2 Task 1/2); stub the registry apps'
    # board fetches so main()-driven tests stay hermetic (no live parlayplay.io GET,
    # no live prophetx.co per-league discovery/markets pulls, no live Rebet
    # CloudFront CDN GET).
    monkeypatch.setattr(ev_run_cli._parlayplay, "fetch_offering", lambda: {"offerings": []})
    monkeypatch.setattr(ev_run_cli._prophetx, "fetch_prophetx_board", lambda key: [])
    monkeypatch.setattr(ev_run_cli._rebet, "fetch_rebet_props", lambda sport_id, league_id, **k: [])
    # WNBA/NBA now carry kalshi_series; stub the Kalshi fetch to empty ladders so the
    # main()-driven tests never touch api.elections.kalshi.com (byte-identical: no
    # ladders -> no prob_rows -> consensus(..., prob_rows=None)).
    monkeypatch.setattr(ev_run_cli, "fetch_kalshi_ladders", lambda series, **k: {})


def _run(tmp_path, monkeypatch, **kw):
    monkeypatch.chdir(tmp_path)
    _patch(monkeypatch, **kw)
    ev_run_cli.main()
    return json.loads((tmp_path / "ev_board.json").read_text(encoding="utf-8"))


def test_no_local_only_app_rides_the_ci_fetcher_list():
    # The CI wall is self-defending (import-time assert in ev_run_cli). Lock it in:
    # no CLOUD_APP_FETCHERS entry may be a local_only app (CI has no browser). In
    # particular onyxodds is local_only and must be sourced only by ev_run_local.
    offenders = [f["name"] for f in ev_run_cli.CLOUD_APP_FETCHERS
                 if APPS.get(f["name"], {}).get("local_only")]
    assert offenders == [], f"local_only app(s) leaked into CLOUD_APP_FETCHERS: {offenders}"
    assert "onyxodds" not in {f["name"] for f in ev_run_cli.CLOUD_APP_FETCHERS}
    assert APPS["onyxodds"]["local_only"] is True


def test_dk_is_mlb_only_other_leagues_run_without_it(tmp_path, monkeypatch):
    board = _run(tmp_path, monkeypatch, leagues=("mlb", "wnba"))

    # DK is attempted for MLB only in CI — WNBA is absent from DK's leagues map
    # (skipped, not dead) yet still joins on Pinnacle alone.
    dk = board["sources"]["dk"]
    assert set(dk["leagues"]) == {"mlb"} and dk["ok"] is True and dk["props"] == 1
    gaus = [r for r in board["props"] if r["player"] == "Kevin Gausman"][0]
    wilson = [r for r in board["props"] if r["player"] == "A'ja Wilson"][0]
    assert gaus["league"] == "mlb" and sorted(gaus["books"]) == ["dk", "pinnacle"]
    assert wilson["league"] == "wnba" and wilson["books"] == ["pinnacle"]


def test_dk_dead_in_ci_is_fail_soft(tmp_path, monkeypatch):
    def _dead_dk():
        raise RuntimeError("Akamai 403")

    board = _run(tmp_path, monkeypatch, leagues=("mlb",), dk=_dead_dk)

    dk = board["sources"]["dk"]
    assert dk["ok"] is False and dk["leagues"]["mlb"]["ok"] is False
    assert "Akamai 403" in dk["leagues"]["mlb"]["error"]
    # MLB still publishes on Pinnacle alone.
    assert [r for r in board["props"] if r["player"] == "Kevin Gausman"][0]["books"] == ["pinnacle"]


def test_build_board_tiers_are_noop_with_single_priced_app(monkeypatch):
    """UD is today's only per-pick-priced platform: soft consensus can never
    reach SOFT_MIN_BOOKS after self-exclusion, so the board must be identical
    to the pre-tier engine's output for the same inputs."""
    from edge import ev_run_cli as cli
    leagues = [("mlb", {"pinnacle_league": 1, "pp_league_id": "2", "ud_sport_id": "MLB",
                        "mlb_team_names": True,
                        "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                               "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
                  "over_american": -120, "under_american": 100}]
    ud_props = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
                 "team": None, "opponent": None,
                 "odds": {"over": {"american": -110, "multiplier": 1.0},
                          "under": {"american": -130, "multiplier": 0.9}}}]
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: [], ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: ud_props,
        pacing_s=0, now_fn=lambda: "T")
    assert failing == []
    assert len(env["props"]) == 1
    assert "anchor_tier" not in env["props"][0]


def test_build_board_soft_tier_survives_self_exclusion_needs_keep_by_book():
    """A prop priced by THREE registry apps (no sharp book) must yield a 'soft' tier
    row after excluding the bet target's own price — which is only possible because
    build_board builds the soft consensus with keep_by_book=True (line: tiers.append
    (("soft", consensus(priced, keep_by_book=True)))). If that flag were dropped,
    exclude_book returns None for every candidate and this row vanishes.

    NOTE (Plan-2 Task 4 vs Task 1 ordering): the plan's brief injects the three apps
    via build_board's `app_fetchers=` parameter, but that plumbing is added by Task 1
    (ParlayPlay adapter), which has NOT landed on this branch. We inject the same
    three priced props through the EXISTING pp_fn instead — merge_boards/dedupe_props
    collapse them into one dfs entry with a 3-platform odds_by_platform, so the soft
    tier sees exactly the same input and exercises the identical keep_by_book line.
    The regression teeth are unchanged (verified: dropping keep_by_book turns this
    RED). When Task 1 lands, app_fetchers defaults to () so this test still passes."""
    from edge import ev_run_cli as cli
    import edge.apps as apps
    leagues = [("mlb", dict(LEAGUES["mlb"]))]
    # three apps price A/Shots 1.5 two-sided; whichever wins is the excluded target.
    def _mk(book, oa, ua):
        return normalize_prop("A", "Shots", 1.5, book,
                              odds={"over": {"american": oa}, "under": {"american": ua}})
    app_props = [_mk("parlayplay", 120, -150), _mk("prophetx", 110, -140),
                 _mk("onyxodds", 115, -145)]
    for name in ("parlayplay", "prophetx", "onyxodds"):
        apps.APPS[name] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": False}
    try:
        env, failing = cli.build_board(
            leagues, {}, {},
            pinnacle_fn=lambda _lg: [], fanduel_fn=lambda **k: [],
            pp_fn=lambda **k: list(app_props), ud_payload_fn=lambda: {},
            ud_parse_fn=lambda *a, **k: [], pacing_s=0, now_fn=lambda: "T")
    finally:
        for name in ("parlayplay", "prophetx", "onyxodds"):
            apps.APPS.pop(name, None)
    soft = [r for r in env["props"] if r.get("anchor_tier") == "soft"]
    assert soft, "soft-tier row disappeared — keep_by_book/self-exclusion regressed in build_board"
    # whichever candidate platform won, ITS own price is excluded from ITS consensus books
    assert soft[0]["dfs_platform"] not in soft[0]["books"]
    assert len(soft[0]["books"]) >= 2                  # SOFT_MIN_BOOKS met by the other two


def test_build_board_survives_fd_none_league():
    """A cross-app league (cs2/lol/soccer) carries fd: None. build_board must not
    crash reading it (foundation Task 7 fd guard)."""
    from edge import ev_run_cli as cli
    cs2 = {"label": "CS2", "enabled": True, "season": ((1, 1), (12, 31)),
           "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None,
           "mlb_team_names": False, "fd": None, "dk_browser": None}
    env, failing = cli.build_board(
        [("cs2", cs2)], {}, {},
        pinnacle_fn=lambda _lg: [], fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: [], ud_payload_fn=lambda: {}, ud_parse_fn=lambda *a, **k: [],
        pacing_s=0, now_fn=lambda: "T")
    assert failing == [] and env["props"] == []


def test_build_board_folds_kalshi_prob_rows(monkeypatch):
    from edge import ev_run_cli as cli
    leagues = [("wnba", {"pinnacle_league": 1, "pp_league_id": "3", "ud_sport_id": "WNBA",
                         "mlb_team_names": False, "kalshi_series": ["KXWNBAPTS"],
                         "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                                "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
                  "line": 24.5, "over_american": -110, "under_american": -110}]
    pp_props = [{"player": "A'ja Wilson", "prop_type": "Points", "line": 24.5,
                 "platform": "PrizePicks", "team": None, "opponent": None, "odds": None}]
    # kalshi ladder that prices the 24.5 line
    monkeypatch.setattr(cli, "fetch_kalshi_ladders",
                        lambda series, **k: {pick_key("A'ja Wilson", "Points"): [(20, 0.7), (25, 0.45), (30, 0.2)]})
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: pp_props, ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: [],
        pacing_s=0, now_fn=lambda: "T")
    assert env["sources"]["kalshi"]["ok"] is True
    # the WNBA Points 24.5 row's consensus now blends pinnacle + kalshi
    row = next(r for r in env["props"] if r["prop_type"] == "Points")
    assert "kalshi" in row.get("books", [])


def test_build_board_no_kalshi_series_creates_no_lane(monkeypatch):
    """A league with no kalshi_series (the fall-back for every non-basketball
    league) must never create a kalshi lane and must never touch the Kalshi
    fetcher — byte-identical to the pre-Kalshi path."""
    from edge import ev_run_cli as cli

    def _boom(*a, **k):
        raise AssertionError("fetch_kalshi_ladders must not be called without kalshi_series")

    monkeypatch.setattr(cli, "fetch_kalshi_ladders", _boom)
    leagues = [("mlb", {"pinnacle_league": 1, "pp_league_id": "2", "ud_sport_id": "MLB",
                        "mlb_team_names": True,
                        "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                               "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
                  "over_american": -120, "under_american": 100}]
    pp_props = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "PrizePicks",
                 "team": None, "opponent": None, "odds": None}]
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: pp_props, ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: [], pacing_s=0, now_fn=lambda: "T")
    assert "kalshi" not in env["sources"]
    assert [r for r in env["props"] if r["player"] == "A"][0]["books"] == ["pinnacle"]


def test_build_board_kalshi_fetch_failure_is_fail_soft(monkeypatch):
    """A raising Kalshi fetch must NOT be fatal: the kalshi lane goes ok=False, the
    run continues, and the row's consensus falls back to the sharp book alone (the
    market is untouched by the failed prob_rows)."""
    from edge import ev_run_cli as cli

    def _dead(series, **k):
        raise RuntimeError("kalshi 503")

    monkeypatch.setattr(cli, "fetch_kalshi_ladders", _dead)
    leagues = [("wnba", {"pinnacle_league": 1, "pp_league_id": "3", "ud_sport_id": "WNBA",
                         "mlb_team_names": False, "kalshi_series": ["KXWNBAPTS"],
                         "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                                "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
                  "line": 24.5, "over_american": -110, "under_american": -110}]
    pp_props = [{"player": "A'ja Wilson", "prop_type": "Points", "line": 24.5,
                 "platform": "PrizePicks", "team": None, "opponent": None, "odds": None}]
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: pp_props, ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: [], pacing_s=0, now_fn=lambda: "T")
    ksrc = env["sources"]["kalshi"]
    assert ksrc["ok"] is False and ksrc["leagues"]["wnba"]["ok"] is False
    assert "kalshi 503" in ksrc["leagues"]["wnba"]["error"]
    row = next(r for r in env["props"] if r["prop_type"] == "Points")
    assert row["books"] == ["pinnacle"] and "kalshi" not in row["books"]


def test_build_board_attaches_line_board_with_app_outlier():
    """A (player, prop_type) quoted by 3 sharp books at one line and by one app
    0.5+ off yields a qualifying line_board entry: sharp consensus, one 'bet'
    outlier on the app side. Confirms build_board fed compute_line_board the raw
    per-book lines (book_rows incl. DK + platform-keyed DFS props) and attached the
    result to the schema-v3 envelope. Kalshi is intentionally never a line_board book."""
    from edge import ev_run_cli as cli
    leagues = [("mlb", {"pinnacle_league": 1, "pp_league_id": "2", "ud_sport_id": "MLB",
                        "mlb_team_names": True,
                        "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                               "market_style": "player-dash-stat"}})]
    pin = [{"book": "pinnacle", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
            "over_american": -120, "under_american": 100}]
    fd = [{"book": "fanduel", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
           "over_american": -115, "under_american": -105}]
    dk = [{"book": "dk", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
           "over_american": -130, "under_american": 100}]
    pp_props = [{"player": "A", "prop_type": "Strikeouts", "line": 8.5, "platform": "PrizePicks",
                 "team": None, "opponent": None, "odds": None}]
    env, failing = cli.build_board(
        leagues, {"mlb": dk}, {"mlb": {"ok": True, "props": 1}},
        pinnacle_fn=lambda _lg: pin, fanduel_fn=lambda **k: fd,
        pp_fn=lambda **k: pp_props, ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: [],
        pacing_s=0, now_fn=lambda: "T")
    assert failing == []
    assert env["schema_version"] == 3
    lb = env["line_board"]
    assert lb, "line_board should be non-empty for a qualifying app outlier"
    e = lb[0]
    assert e["league"] == "mlb"
    assert e["player"] == "A" and e["prop_type"] == "Strikeouts"
    assert e["consensus"] == 6.5
    assert e["agree"] == 3                       # pinnacle + fanduel + dk hold 6.5
    assert len(e["outliers"]) == 1
    o = e["outliers"][0]
    assert o["book"] == "prizepicks"             # platform lowercased to the book key
    assert o["side"] == "under"                  # app line 8.5 above consensus -> bet under
    assert o["kind"] == "bet"


def test_build_board_line_board_empty_without_discrepancy(tmp_path, monkeypatch):
    """A run whose every source agrees (all 6.5) has no qualifying outlier, so the
    additive line_board field is present but empty on a schema-v3 envelope."""
    board = _run(tmp_path, monkeypatch, leagues=("mlb",))
    assert board["schema_version"] == 3
    assert board["line_board"] == []
