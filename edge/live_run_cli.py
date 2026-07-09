"""Feed 3 (Live EV) engine — runs on YOUR machine on game nights. Ctrl+C to stop.

Run:  python -m edge.live_run_cli

Every ~12s: pull Underdog's LIVE lines + the book scrapers, devig to consensus
(edge/ev.py, verbatim), open/refresh/expire alerts at +4.0 pts, attach GUMBO game
context, write live_board.json (read by the locally-running dashboard) and the
append-only live/YYYY-MM-DD.db archive. Books are polled every other tick — their
lines move slower than UD's and it halves the request volume. Everything is
fail-soft: a dead source is a red chip in the board, never a crash."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from edge.data.underdog import fetch_live_board
from edge.data.dk import fetch_dk_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.mlb import fetch_schedule_raw, fetch_live_feed, parse_live_state
from edge.ev import consensus, ev_rows   # Feed 2's devig engine, reused verbatim
from edge.livefeed import update_alerts, context_line
from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary
from edge.sources import dedupe_props

TICK_SECONDS = 12


def _now():
    return datetime.now(timezone.utc).isoformat()


def _et_today():
    return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def _pull(name, fn, health):
    try:
        out = fn()
        health[name] = {"ok": True, "at": _now()}
        return out
    except Exception as e:
        health[name] = {"ok": False, "error": str(e)[:200], "at": _now()}
        return []


def _live_game_pks(schedule):
    pks = []
    for date in schedule.get("dates", []):
        for g in date.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") == "Live":
                pks.append(g.get("gamePk"))
    return pks


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning (e.g. Avast's
    Web Shield, which MITMs sportsbook domains with its own root) doesn't SSL-block
    the book fetchers. No-op on machines without such a proxy; best-effort so a
    missing truststore never stops the engine."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass


def main():
    _trust_os_store()
    today = _et_today()
    Path("live").mkdir(exist_ok=True)
    conn = open_store(f"live/{today}.db")
    alerts, tick, book_rows = {}, 0, []
    print(f"live engine up — {today}, tick {TICK_SECONDS}s. Ctrl+C to stop.")
    try:
        while True:
            t0 = time.monotonic()
            health = {}
            ud_live = _pull("underdog_live", fetch_live_board, health)
            if tick % 2 == 0:   # books every other tick — they move slower than UD
                rows = []
                rows += _pull("dk", fetch_dk_props, health)
                rows += _pull("pinnacle", fetch_pinnacle_props, health)
                rows += _pull("fanduel", fetch_fd_props, health)
                if rows:
                    book_rows = rows
            games = []
            try:
                for pk in _live_game_pks(fetch_schedule_raw(today)):
                    games.append(parse_live_state(fetch_live_feed(pk)))
                health["gumbo"] = {"ok": True, "at": _now()}
            except Exception as e:
                health["gumbo"] = {"ok": False, "error": str(e)[:200], "at": _now()}

            market = consensus(book_rows)
            rows, _unmatched = ev_rows(dedupe_props(ud_live), market)
            merged_state = {"player_stats": {}}
            for g in games:
                merged_state["player_stats"].update(g.get("player_stats", {}))
                merged_state.update({k: g.get(k) for k in ("inning", "half", "outs")})
            alerts, opened, closed = update_alerts(alerts, rows, _now())
            for a in alerts.values():
                a["context"] = context_line(a, merged_state)
            for a in opened:
                log_alert_open(conn, a)
                print(f"ALERT  {a['player']} {a['prop_type']} {a['side']} {a['line']} "
                      f"+{a['market_edge'] * 100:.1f} pts  {a.get('context') or ''}")
            for a in closed:
                log_alert_close(conn, a)
            log_snapshot(conn, _now(), "tick",
                         {"ud_live": len(ud_live), "book_rows": len(book_rows),
                          "alerts": len(alerts), "games": len(games)})

            board = {"generated_at": _now(), "tick_seconds": TICK_SECONDS, "sources": health,
                     "games": games, "alerts": sorted(alerts.values(),
                                                      key=lambda a: a["opened_at"], reverse=True),
                     "closed_recent": closed[-10:], "summary": night_summary(conn)}
            Path("live_board.json").write_text(json.dumps(board), encoding="utf-8")

            tick += 1
            time.sleep(max(1.0, TICK_SECONDS - (time.monotonic() - t0)))
    except KeyboardInterrupt:
        print("\nstopped.", night_summary(conn))


if __name__ == "__main__":
    main()
