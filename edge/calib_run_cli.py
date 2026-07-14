"""CLI: fit the per-prop dispersion priors in edge/lines.py from archived closing
consensus vs realized box scores, and write the report to docs/calibration/.

Run:  python -m edge.calib_run_cli --days 30   (weekly via calibrate-dispersion.yml;
needs BLOB_READ_WRITE_TOKEN + box-score access — statsapi for MLB, ESPN for WNBA)

Thin wiring only: all logic lives in edge/calib.py. This module lists the archive
boards in the window, downloads them, fetches each (league, date)'s box scores
fail-soft, and hands everything to calib for grading / fitting / validation /
rendering. Reads history, changes nothing — the DISPERSION dict in edge/lines.py
is still updated BY HAND from the report (a constants change that moves real bets
stays human-reviewed).

WNBA box scores come from ESPN's public site.api (edge/data/wnba.py), verified
working LOCALLY only; datacenter reachability is unproven. If CI can't reach ESPN,
WNBA rows grade as player_missing and only local runs contribute WNBA data — the
report's join-misses line says so; that is expected, not a failure.

Exit 0 even when every prop gates (an empty report is honest). Exit nonzero only
on infrastructure failure — an unreachable Blob makes list_archive_paths raise,
which propagates. Behind a TLS-intercepting proxy (Avast on the dev box), main()
injects truststore first so *.vercel-storage.com / statsapi don't SSL-block."""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import edge.lines as lines
from edge.calib import (closing_consensus, cross_line_log_loss, fit_all,
                        grade_observations, render_report, stamp_to_et_date)
from edge.clv_run_cli import list_snapshot_paths
from edge.backtest_run_cli import day_stats as mlb_day_stats
from edge.data.wnba import wnba_day_stats

_ET = ZoneInfo("America/New_York")
ARCHIVE_PREFIX = "ev/archive/"
OUT_DIR = Path("docs/calibration")
_URL_BY_PATH = {}   # pathname -> public URL, populated by list_archive_paths


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning (Avast's
    Web Shield MITMs *.vercel-storage.com and statsapi with its own root) doesn't
    SSL-block the fetchers. No-op in CI where truststore isn't installed and isn't
    needed — hence the narrow ImportError guard."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def _et_window(days):
    """(start, end) ET calendar dates as ISO strings for a `days`-back window."""
    end = datetime.now(_ET).date()
    return (end - timedelta(days=days)).isoformat(), end.isoformat()


def list_archive_paths(days):
    """Archive pathnames whose stamp ET-date falls in the last `days` — filtered
    BEFORE any download (each board is 1-3MB; --days 30 is hundreds of files).
    Populates _URL_BY_PATH for fetch_board and prints the in-window count."""
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    by_path = list_snapshot_paths(token, prefix=ARCHIVE_PREFIX)
    start, end = _et_window(days)
    wanted = []
    for path, url in by_path.items():
        d = stamp_to_et_date(path)
        if d is None or d < start or d > end:
            continue
        _URL_BY_PATH[path] = url
        wanted.append(path)
    wanted.sort()
    print(f"archive: {len(wanted)} boards in window {start}..{end} "
          f"(of {len(by_path)} archived)")
    return wanted


def fetch_board(path):
    """Download and parse one archived EV board by its listed public URL."""
    r = requests.get(_URL_BY_PATH[path], timeout=60)
    r.raise_for_status()
    return r.json()


def stats_for(league, date):
    """One {player_lower: statsdict} map for a (league, date): MLB from statsapi
    box scores, WNBA from ESPN. Unknown leagues contribute nothing."""
    if league == "mlb":
        return mlb_day_stats(date)
    if league == "wnba":
        return wnba_day_stats(date)
    return {}


def _nest_by_league(keyed):
    """{(league, prop_type): value} -> {league: {prop_type: value}} for a
    JSON-serializable report (tuple keys aren't JSON-encodable)."""
    out = {}
    for (league, prop), value in keyed.items():
        out.setdefault(league, {})[prop] = value
    return out


def main(argv=None):
    _trust_os_store()
    ap = argparse.ArgumentParser(prog="calib_run_cli")
    ap.add_argument("--days", type=int, default=30,
                    help="calibration look-back window in days (default 30)")
    args = ap.parse_args(argv)

    window = _et_window(args.days)
    paths = list_archive_paths(args.days)

    boards_by_path = {}
    for path in paths:
        try:
            boards_by_path[path] = fetch_board(path)
        except Exception as e:   # a single bad archive must not kill the run
            print(f"  board {path} failed: {e}")

    consensus = closing_consensus(boards_by_path)

    # Box scores per (league, date), only for leagues that actually appear that
    # date, each fetch fail-soft: one dead source/date can't take down the run.
    stats_by_date = {}
    for date, day in consensus.items():
        merged = {}
        for league in sorted({obs["league"] for obs in day.values()}):
            try:
                merged.update(stats_for(league, date))
            except Exception as e:
                print(f"  stats {league} {date}: FAILED ({e})")
        stats_by_date[date] = merged

    graded, misses = grade_observations(consensus, stats_by_date)
    fits = fit_all(graded)

    # CONTROLLER: an unraised iterations==20 is the estimator's non-convergence
    # tell — a c that never settled must never reach a paste-ready block. fits is
    # keyed by (league, prop_type).
    for key in sorted(fits):
        if fits[key].get("iterations") == 20:
            print(f"calib: dropped non-converged fit {key[0]}/{key[1]} (iterations==20)")
    fits = {k: f for k, f in fits.items() if f.get("iterations") != 20}

    # Cross-line validation: prior priors vs the fitted values merged over them
    # (converged, trusted-or-provisional — the only fits left after the drop). The
    # merge is league-nested: a fitted c lands in its own league's bucket only.
    val_old = cross_line_log_loss(graded, lines.DISPERSION)
    new_disp = {lg: dict(props) for lg, props in lines.DISPERSION.items()}
    for (league, prop), f in fits.items():
        new_disp.setdefault(league, {})[prop] = f["c"]
    val_new = cross_line_log_loss(graded, new_disp)

    report = render_report(fits, val_old, val_new, misses, window)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(_ET).strftime("%Y-%m-%d")
    md_path = OUT_DIR / f"dispersion-{today}.md"
    json_path = OUT_DIR / f"dispersion-{today}.json"
    md_path.write_text(report, encoding="utf-8")
    json_path.write_text(json.dumps({
        "window": {"start": window[0], "end": window[1]},
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "n_graded": len(graded),
        "fits": _nest_by_league(fits),
        "validation": {"prior": _nest_by_league(val_old),
                       "fitted": _nest_by_league(val_new)},
        "misses": misses,
    }, indent=1), encoding="utf-8")

    print(f"calib: {len(graded)} graded, {len(fits)} fits, report -> {md_path}")


if __name__ == "__main__":
    sys.exit(main())
