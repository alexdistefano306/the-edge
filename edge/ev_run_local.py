"""CLI: build ev_board.json on YOUR machine — Feed 2's market-EV list, with DK
folded in via the LOCAL browser fetcher.

Run:  python -m edge.ev_run_local

LOCAL-ONLY: unlike edge/ev_run_cli.py (the CI version, which calls the plain-HTTP
edge/data/dk.py and reports DK dead behind Akamai), this entrypoint pulls DK via
edge.data.dk_browser.fetch_dk_props_browser_multi — a Camoufox stealth browser on
YOUR residential IP that sources every active league's DK in ONE session (static
ids for mlb/wnba, live tournament discovery for tennis). It will NOT work in
GitHub CI (no browser, no residential IP); run it locally, then publish
ev_board.json with the existing scripts/publish-ev-blob.mjs.

Everything else — the per-league loop, consensus, DFS join, per-league fail-soft
health and match-failure exit — is the SHARED core from ev_run_cli (build_board /
_publish); only DK's fetch differs, so it lives here. Every source is
independently fail-soft per league: blocked sources report ok=false and the rest
carry on; zero book sources still publishes an all-dead envelope."""
from edge.ev_run_cli import build_board, _publish, PP_PACING_S, CLOUD_APP_FETCHERS
from edge.leagues import active_leagues
from edge.data.dk_browser import fetch_dk_props_browser_multi
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.prizepicks import fetch_board as fetch_pp
from edge.data.underdog import fetch_payload as fetch_ud_payload, parse_over_unders as parse_ud
from edge.data import onyxodds as _onyxodds

# LOCAL app fetchers = the CLOUD ones PLUS every local_only app that needs the
# user's logged-in browser. The local runner is a SUPERSET of ev_run_cli: it runs
# the cloud apps AND the browser-only ones. OnyxOdds is local_only — it
# authenticates with an in-memory bearer token, so (like DK) it can only be sourced
# from the user's live Camoufox session and MUST NEVER be added to ev_run_cli's
# CLOUD_APP_FETCHERS (CI has no browser/session). It rides the app_fetchers
# contract like ProphetX: payload_fn returns the truthy sentinel True (no shared
# whole-board GET — each league is its own authenticated browser fetch), parse_fn
# does the per-league browser fetch + pure parse, and build_board's per-league
# try/except keeps a dead onyx lane fail-soft. Needs the ONE-TIME login
# `python -m edge.onyx_login_cli` first (persistent profile) — the app is a hard
# login wall, so a fresh/ephemeral profile can never capture a bearer.
LOCAL_APP_FETCHERS = CLOUD_APP_FETCHERS + [
    {"name": "onyxodds", "payload_fn": lambda: True,   # truthy sentinel: no shared payload
     "parse_fn": lambda payload, key, cfg: _onyxodds.parse_mainlines(
         _onyxodds.fetch_onyxodds_board(key), key)},
]


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning (e.g. Avast's
    Web Shield, which MITMs sportsbook domains with its own root) doesn't SSL-block
    the book fetchers. No-op on machines without such a proxy; best-effort so a
    missing truststore never stops the run. Injected explicitly here (rather than
    relying on DK's fetcher doing it internally) so Pinnacle/FanDuel/PrizePicks/
    Underdog get the patched SSL context even if DK's pull is skipped or reordered."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass


def _dk_multi_rows(leagues):
    """LOCAL DK: every active league's dk_browser cfg pulled in ONE Camoufox
    session. A whole-session failure (e.g. camoufox launch) marks every attempted
    league dead; the run still publishes on the other books. Per-league failures
    inside the session are already folded into health_by_key by the fetcher."""
    cfgs = [{"key": key, **cfg["dk_browser"]} for key, cfg in leagues]
    try:
        return fetch_dk_props_browser_multi(cfgs)
    except Exception as e:
        print(f"dk: DEAD ({e})")
        dead = {c["key"]: {"ok": False, "props": 0, "error": str(e)[:200]} for c in cfgs}
        return {}, dead


def main():
    _trust_os_store()
    leagues = active_leagues()
    dk_rows, dk_health = _dk_multi_rows(leagues)
    env, failing = build_board(
        leagues, dk_rows, dk_health,
        pinnacle_fn=fetch_pinnacle_props, fanduel_fn=fetch_fd_props, pp_fn=fetch_pp,
        ud_payload_fn=fetch_ud_payload, ud_parse_fn=parse_ud, pacing_s=PP_PACING_S,
        app_fetchers=LOCAL_APP_FETCHERS)
    _publish(env, failing)


if __name__ == "__main__":
    main()
