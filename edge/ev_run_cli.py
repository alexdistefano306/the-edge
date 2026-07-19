"""CLI: build ev_board.json — Feed 2's market-EV list (no model, no skill).

Run:  python -m edge.ev_run_cli

Multi-sport: the run LOOPS active_leagues() (mlb/wnba/tennis today; fall sports
pre-wired disabled) instead of hardcoding MLB. Per league it builds a book
consensus (Pinnacle + FanDuel + DK) and a DFS board (PrizePicks + Underdog),
devigs, and tags every emitted row with its league. The shared multi-league core
(build_board/_publish) lives here and is imported by the LOCAL runner
(edge/ev_run_local.py), which only swaps DK's plain-HTTP fetch for the Camoufox
browser fetch — everything else is identical.

Every source (DK, Pinnacle, FanDuel, PrizePicks, Underdog) is independently
fail-soft PER LEAGUE: a source blocked for one league reports ok=false for that
league in the envelope and the rest carry on. Health is league-scoped so one
league's dead source can't hide behind another's healthy one. Zero book sources
still publishes an all-dead envelope so the dashboard shows staleness honestly.

DK in CI is MLB-only: edge/data/dk.py is plain HTTP and Akamai blocks it for
every league regardless, so the other leagues simply run without DK here. The
LOCAL runner sources every league's DK via the browser. Designed to run in CI
(ev.yml) or locally when CI IPs are blocked."""
import json
import time
from datetime import datetime, timezone

from edge.ev import consensus, ev_rows, ev_envelope, match_failure
from edge.discrepancy import compute_line_board
from edge.leagues import active_leagues
from edge.sources import merge_boards, dedupe_props
from edge.anchor import app_book_rows
from edge.apps import anchor_apps, APPS
from edge.data.dk import fetch_dk_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.prizepicks import fetch_board as fetch_pp
from edge.data.underdog import fetch_payload as fetch_ud_payload, parse_over_unders as parse_ud
from edge.data.kalshi import fetch_kalshi_ladders, kalshi_prob_rows
from edge.data import parlayplay as _parlayplay
from edge.data import prophetx as _prophetx
from edge.data import rebet as _rebet


def _rebet_parse_fn(payload, key, cfg):
    """Rebet has no shared whole-board payload (like ProphetX): sport_id/league_id
    come from the league's own cfg["rebet"]. A league with no rebet config there
    (falsy, e.g. MLB/tennis at recon time) is skipped silently -> []."""
    rcfg = cfg.get("rebet")
    if not rcfg:
        return []
    return _rebet.fetch_rebet_props(rcfg["sport_id"], rcfg["league_id"])


# Registry apps with local_only False. Each: one shared-payload GET (fetched ONCE,
# like Underdog) + a parse_fn(payload, league_key, cfg) -> props. Fail-soft: a dead
# payload marks every league dead for that app. ev_run_local extends this list with
# the local_only apps. payload_fn is wrapped in a lambda (not a bare reference) so a
# test can monkeypatch the module's fetch and have it take effect at call time.
CLOUD_APP_FETCHERS = [
    {"name": "parlayplay", "payload_fn": lambda: _parlayplay.fetch_offering(),
     "parse_fn": lambda payload, key, cfg: _parlayplay.parse_offering(
         payload, key, mlb_team_names=cfg["mlb_team_names"])},
    # ProphetX has NO single whole-board GET — it discovers events per league — so
    # payload_fn returns the truthy sentinel True (NOT None, which build_board's
    # payload-fail-soft branch treats as a dead payload and skips). parse_fn ignores
    # payload and calls fetch_prophetx_board(key), whose per-event try/except is
    # itself fail-soft. Unsupported leagues return [].
    {"name": "prophetx", "payload_fn": lambda: True,   # truthy sentinel: no shared payload
     "parse_fn": lambda payload, key, cfg: _prophetx.fetch_prophetx_board(key)},
    # Rebet also has NO single whole-board GET (each category is its own per-league
    # CDN request, sport_id/league_id supplied by the league's own cfg["rebet"]) —
    # same truthy-sentinel shape as ProphetX. A league with no rebet config
    # (cfg["rebet"] falsy, e.g. MLB/tennis at recon time) is skipped silently,
    # same convention as pinnacle_league/fd.
    {"name": "rebet", "payload_fn": lambda: True,   # truthy sentinel: no shared payload
     "parse_fn": _rebet_parse_fn},
]

# Self-defending CI wall: a local_only app (needs the user's logged-in browser,
# e.g. onyxodds) must NEVER ride the CI fetcher list — CI has no browser/session,
# and mis-adding one would silently make every league's onyx lane dead in prod.
# ev_run_local owns local_only apps via its own LOCAL_APP_FETCHERS. This turns the
# convention into an import-time invariant (a loud failure, not a silent lane).
_local_only_in_ci = [f["name"] for f in CLOUD_APP_FETCHERS
                     if APPS.get(f["name"], {}).get("local_only")]
assert not _local_only_in_ci, (
    f"local_only app(s) in CLOUD_APP_FETCHERS: {_local_only_in_ci} — CI has no "
    f"browser/session; move them to ev_run_local.LOCAL_APP_FETCHERS")

# PrizePicks partner-api sits behind Cloudflare rate limiting: two /projections
# pulls back-to-back 429 ("Error 1015"), so we pace successive PP LEAGUE fetches
# (not the intra-fetch 429 retry, which prizepicks.py owns). Tests set this to 0.
PP_PACING_S = 30


def _now():
    return datetime.now(timezone.utc).isoformat()


def _pull_into(src_health, name, key, fn):
    """Run one source's per-league fetch, record its health under
    src_health['leagues'][key], and return its rows ([] on failure). Fail-soft:
    a raise here (the fetcher's hard-failure signal) never propagates."""
    try:
        out = fn()
        src_health["leagues"][key] = {"ok": True, "props": len(out)}
        return out
    except Exception as e:
        print(f"{name}[{key}]: DEAD ({e})")
        src_health["leagues"][key] = {"ok": False, "props": 0, "error": str(e)[:200]}
        return []


def _ud_for_league(src_health, key, cfg, ud_payload, ud_err, ud_parse_fn):
    """Underdog props for one league, parsed from the ONE shared v5 payload (never
    re-fetched per league — it is a ~9MB response). A dead shared fetch marks every
    UD league dead with that error; a league with no ud_sport_id is skipped silently
    (absent from the UD leagues map, not an error)."""
    sport = cfg.get("ud_sport_id")
    if not sport:
        return []
    if ud_payload is None:
        src_health["leagues"][key] = {"ok": False, "props": 0,
                                      "error": ud_err or "underdog payload unavailable"}
        return []
    try:
        props = ud_parse_fn(ud_payload, sport_id=sport, mlb_team_names=cfg["mlb_team_names"])
        src_health["leagues"][key] = {"ok": True, "props": len(props)}
        return props
    except Exception as e:
        src_health["leagues"][key] = {"ok": False, "props": 0, "error": str(e)[:200]}
        return []


def _finalize(src_health, now):
    """Per-league leaves -> a source envelope entry. ok = every ATTEMPTED league ok
    (vacuously ok when a source was configured for no active league); props sums
    across leagues; the per-league detail rides along for the dashboard."""
    leagues = src_health["leagues"]
    return {"ok": all(v["ok"] for v in leagues.values()), "fetched_at": now,
            "props": sum(v["props"] for v in leagues.values()), "leagues": leagues}


def build_board(leagues, dk_rows_by_league, dk_leagues_health, *,
                pinnacle_fn, fanduel_fn, pp_fn, ud_payload_fn, ud_parse_fn,
                pacing_s, now_fn=_now, app_fetchers=()):
    """Shared multi-league core. `leagues` is active_leagues()'s (key, cfg) list;
    DK is pre-fetched by the caller (plain-HTTP MLB in CI, browser multi locally)
    into rows-by-league + per-league health, since only DK differs between runners.

    Returns (envelope, failing_leagues). Per league: book consensus (Pinnacle where
    configured + FanDuel + DK) x DFS (PrizePicks + Underdog) -> EV rows tagged with
    the league. failing_leagues names leagues where both sides had data but nothing
    joined (key drift) — the caller fails loudly AFTER writing the board."""
    now = now_fn()
    # Underdog: one shared v5 GET (all sports, ~9MB) parsed per league. Fail-soft
    # here so a dead payload marks every UD league dead without stopping the run.
    ud_payload, ud_err = None, None
    try:
        ud_payload = ud_payload_fn()
    except Exception as e:
        ud_err = str(e)[:200]
        print(f"underdog: DEAD ({e})")

    # Registry-app boards: each fetched once (whole-board GET), parsed per league.
    app_payloads = {}
    for af in app_fetchers:
        try:
            app_payloads[af["name"]] = (af["payload_fn"](), None)
        except Exception as e:
            print(f"{af['name']}: DEAD ({e})")
            app_payloads[af["name"]] = (None, str(e)[:200])

    src = {name: {"leagues": {}} for name in ("pinnacle", "fanduel", "prizepicks", "underdog")}
    all_rows, total_unmatched, failing = [], 0, []
    disc_records = []   # raw per-book lines fed to the cross-book line-discrepancy view
    pp_started = False

    for key, cfg in leagues:
        book_rows = []
        # Pinnacle skipped silently where the league has no pinnacle_league (tennis).
        if cfg.get("pinnacle_league"):
            book_rows += _pull_into(src["pinnacle"], "pinnacle", key,
                                    lambda: pinnacle_fn(cfg["pinnacle_league"]))
        fd = cfg.get("fd")
        if fd:
            book_rows += _pull_into(src["fanduel"], "fanduel", key, lambda: fanduel_fn(
                event_type=fd["event_type"], tabs=fd["tabs"],
                competition_ids=fd.get("competition_ids"),
                market_style=fd.get("market_style", "player-dash-stat"),
                within_hours=fd.get("within_hours")))
        book_rows += dk_rows_by_league.get(key, [])

        # PrizePicks: pace between successive league pulls (never after the last).
        if pp_started and pacing_s:
            time.sleep(pacing_s)
        pp_props = _pull_into(src["prizepicks"], "prizepicks", key, lambda: pp_fn(
            league_id=cfg["pp_league_id"], mlb_team_names=cfg["mlb_team_names"]))
        pp_started = True
        ud_props = _ud_for_league(src["underdog"], key, cfg, ud_payload, ud_err, ud_parse_fn)

        app_props = []
        for af in app_fetchers:                                   # registry-app boards
            payload, err = app_payloads[af["name"]]
            lane = src.setdefault(af["name"], {"leagues": {}})
            if payload is None:
                lane["leagues"][key] = {"ok": False, "props": 0,
                                        "error": err or "payload unavailable"}
                continue
            app_props += _pull_into(lane, af["name"], key,
                                    lambda af=af, payload=payload: af["parse_fn"](payload, key, cfg))

        # Cross-book line-discrepancy records: one per book/platform per quoted line,
        # from the raw lines already in scope (book_rows now includes DK; every DFS/app
        # prop keyed by its platform). Kalshi is intentionally excluded — it lives in
        # prob_rows and prices lines rather than setting its own. compute_line_board
        # (after the loop) collapses these into the discrepancy view; the EV rows below
        # are untouched by it.
        for r in book_rows:
            disc_records.append({"league": key, "player": r["player"],
                                 "prop_type": r["prop_type"], "line": r["line"], "book": r["book"]})
        for prop in pp_props + ud_props + app_props:
            disc_records.append({"league": key, "player": prop["player"],
                                 "prop_type": prop["prop_type"], "line": prop["line"],
                                 "book": prop["platform"]})
        dfs = dedupe_props(merge_boards(pp_props, ud_props, app_props))

        # Kalshi prices the DFS lines, so it runs AFTER dfs is built: per-(player,
        # stat) survival ladders fetched only for leagues carrying a kalshi_series,
        # folded into the book consensus as pre-devigged prob_rows (a peer of the
        # sharp books). Fail-soft via _pull_into — a dead fetch marks the kalshi lane
        # and leaves market untouched. No kalshi_series => no lane, no fetch, and
        # consensus(..., prob_rows=None) stays byte-identical to the pre-Kalshi path.
        kalshi_series = cfg.get("kalshi_series") or []
        krows = []
        if kalshi_series:
            def _kalshi(series=kalshi_series, dfs=dfs):
                return kalshi_prob_rows(fetch_kalshi_ladders(series), dfs)
            krows = _pull_into(src.setdefault("kalshi", {"leagues": {}}), "kalshi", key, _kalshi)
        market = consensus(book_rows, prob_rows=krows or None)
        # Cross-app tiers: any platform carrying per-pick American prices feeds a
        # by_book consensus. anchor_app = registry anchor-grade apps only; soft =
        # every priced app (self-exclusion happens at row time in ev_rows).
        priced = app_book_rows(dfs)
        tiers = []
        anchor_names = set(anchor_apps())
        anchor_rows = [r for r in priced if r["book"] in anchor_names]
        if anchor_rows:
            tiers.append(("anchor_app", consensus(anchor_rows, keep_by_book=True)))
        if priced:
            tiers.append(("soft", consensus(priced, keep_by_book=True)))
        rows_k, unmatched_k = ev_rows(dfs, market, app_markets=tiers or None)
        for r in rows_k:
            r["league"] = key
        all_rows += rows_k
        total_unmatched += unmatched_k
        if match_failure(rows_k, market, dfs):
            failing.append(key)

    sources = {"dk": _finalize({"leagues": dk_leagues_health}, now)}
    for name in src:                                              # includes dynamic app lanes
        sources[name] = _finalize(src[name], now)
    env = ev_envelope(all_rows, total_unmatched, sources, now)
    env["line_board"] = compute_line_board(disc_records)
    return env, failing


def _publish(env, failing):
    """Write ev_board.json, log a one-line summary, then — AFTER the write so
    healthy leagues still publish — fail loudly if any league's join collapsed.
    Same pre-2026-07-10 zero-join rationale, now league-scoped."""
    with open("ev_board.json", "w", encoding="utf-8") as f:
        json.dump(env, f)
    rows = env["props"]
    edged = sum(1 for r in rows if r.get("line_match"))
    s = env["sources"]
    print(f"ev_board: {edged} edged rows ({len(rows)} total), {env['unmatched_count']} unmatched; "
          f"books: dk={s['dk']['ok']} pinnacle={s['pinnacle']['ok']} fanduel={s['fanduel']['ok']} "
          f"dfs: pp={s['prizepicks']['ok']} ud={s['underdog']['ok']}")
    if failing:
        raise SystemExit("ev_board: MATCH FAILURE for league(s) " + ", ".join(failing) +
                         " — book and DFS keys no longer join; check source naming (player/stat) drift")


def _dk_mlb_rows(leagues):
    """CI DK: MLB-only plain HTTP (Akamai blocks every league; the rest run without
    DK in CI). Fetched once when MLB is active, else absent from DK health (skipped,
    not dead)."""
    if not any(key == "mlb" for key, _ in leagues):
        return {}, {}
    try:
        rows = fetch_dk_props()
        return {"mlb": rows}, {"mlb": {"ok": True, "props": len(rows)}}
    except Exception as e:
        print(f"dk[mlb]: DEAD ({e})")
        return {"mlb": []}, {"mlb": {"ok": False, "props": 0, "error": str(e)[:200]}}


def main():
    leagues = active_leagues()
    dk_rows, dk_health = _dk_mlb_rows(leagues)
    env, failing = build_board(
        leagues, dk_rows, dk_health,
        pinnacle_fn=fetch_pinnacle_props, fanduel_fn=fetch_fd_props, pp_fn=fetch_pp,
        ud_payload_fn=fetch_ud_payload, ud_parse_fn=parse_ud, pacing_s=PP_PACING_S,
        app_fetchers=CLOUD_APP_FETCHERS)
    _publish(env, failing)


if __name__ == "__main__":
    main()
