"""CLI: build ev_board.json on YOUR machine — Feed 2's market-EV list, with DK
folded in via the LOCAL browser fetcher.

Run:  python -m edge.ev_run_local

LOCAL-ONLY: unlike edge/ev_run_cli.py (the CI version, which calls the plain-HTTP
edge/data/dk.py and reports DK dead behind Akamai), this entrypoint pulls DK via
edge.data.dk_browser.fetch_dk_props_browser — a Camoufox stealth browser on YOUR
residential IP. It will NOT work in GitHub CI (no browser, no residential IP);
run it locally, then publish ev_board.json with the existing scripts/publish-ev-blob.mjs.

Every source (DK, Pinnacle, FanDuel, PrizePicks, Underdog) is independently fail-soft:
blocked sources report ok=false in the envelope and the rest carry on. Zero book
sources still publishes an all-dead envelope so the dashboard shows staleness
honestly."""
import json
from datetime import datetime, timezone

from edge.ev import consensus, ev_rows, ev_envelope, match_failure
from edge.data.dk_browser import fetch_dk_props_browser
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.prizepicks import fetch_board as fetch_pp
from edge.data.underdog import fetch_board as fetch_ud
from edge.sources import merge_boards, dedupe_props


def _pull(name, fn):
    try:
        out = fn()
        return out, {"ok": True, "fetched_at": _now(), "props": len(out)}
    except Exception as e:
        print(f"{name}: DEAD ({e})")
        return [], {"ok": False, "fetched_at": _now(), "error": str(e)[:200]}


def _now():
    return datetime.now(timezone.utc).isoformat()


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


def main():
    _trust_os_store()
    dk_rows, dk_health = _pull("dk", fetch_dk_props_browser)
    pin_rows, pin_health = _pull("pinnacle", fetch_pinnacle_props)
    fd_rows, fd_health = _pull("fanduel", fetch_fd_props)
    pp_props, pp_health = _pull("prizepicks", fetch_pp)
    ud_props, ud_health = _pull("underdog", fetch_ud)

    market = consensus(dk_rows + pin_rows + fd_rows)
    dfs = dedupe_props(merge_boards(pp_props, ud_props))
    rows, unmatched = ev_rows(dfs, market)

    env = ev_envelope(rows, unmatched,
                      {"dk": dk_health, "pinnacle": pin_health, "fanduel": fd_health,
                       "prizepicks": pp_health, "underdog": ud_health},
                      _now())
    with open("ev_board.json", "w", encoding="utf-8") as f:
        json.dump(env, f)
    edged = [r for r in rows if r.get("line_match")]
    print(f"ev_board: {len(edged)} edged rows ({len(rows)} total), {unmatched} unmatched, "
          f"books: dk={dk_health['ok']} pinnacle={pin_health['ok']} fanduel={fd_health['ok']}")
    # Books and DFS both returned data but zero rows joined -> key drift, not a quiet
    # slate. Fail the run (after writing the board) so it's obvious instead of quietly
    # publishing an empty board — the pre-2026-07-10 failure mode.
    if match_failure(rows, market, dfs):
        raise SystemExit("ev_board: MATCH FAILURE — book and DFS keys no longer join; "
                         "check source naming (player/stat) drift")


if __name__ == "__main__":
    main()
