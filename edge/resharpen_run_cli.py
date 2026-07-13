"""CLI: weekly re-sharpen the ENABLED cloud apps against a live sharp consensus, so
an app that sharpens over time is flagged for target->anchor (or a degraded anchor
back to target). Piggybacks calibrate-dispersion.yml (Mondays ~9am ET). Writes a
dated report to docs/calibration/sharpness-<date>.{md,json}; the actual edge/apps.py
`role` flip is a human-reviewed one-line edit -- the SAME policy as the DISPERSION
constants (a change that moves real bets stays human-reviewed). This module only
measures and RECOMMENDS; it NEVER auto-edits the registry.

It also carries a KALSHI arm (advisory too): Kalshi is a probability SOURCE folded
into the book consensus (edge.data.kalshi), NOT a DFS app in edge/apps.py, so there
is no `role` to flip -- the arm only re-checks whether Kalshi's P(over) still prices
like the sharp consensus over the same board and RECOMMENDS trust/hold. It never
auto-edits anything.

Run:  python -m edge.resharpen_run_cli   (weekly via calibrate-dispersion.yml)

Fully fail-soft / network-tolerant, exactly like calib_run_cli: CI runners are
datacenter-blocked from some prop hosts, so a blocked app (dead payload, dead
league, or too few live overlaps) lands as "insufficient live data" in the report
rather than crashing the run. local_only apps (DK/Camoufox pattern) have no logged-
in session in CI and are listed as skipped. The app->fetcher mapping is REUSED from
edge.ev_run_cli.CLOUD_APP_FETCHERS so it can never drift from the EV feed.

Stdlib only + the project's deps; runs on the runner's Python 3.12 and the local
3.14. Behind a TLS-intercepting proxy (Avast on the dev box) main() injects
truststore first so the sharp/app hosts don't SSL-block."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from edge.anchor import SHARPNESS_MIN_N, app_book_rows, sharpness_report
from edge.apps import APPS
from edge.ev import consensus
from edge.leagues import active_leagues
from edge.recon_sharpness_cli import sharp_rows

_ET = ZoneInfo("America/New_York")
OUT_DIR = Path("docs/calibration")


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning doesn't
    SSL-block the fetchers. No-op in CI (truststore not installed, not needed)."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def resharpen(apps_registry, app_rows_by_app, sharp_market):
    """Pure: {app: {"role", "report"}} for each ENABLED app that has captured book
    rows. sharpness_report is the spec's verdict (median two-sided devig gap over
    >= SHARPNESS_MIN_N overlaps). Apps with no rows (blocked host, or local-only
    skipped in CI) are simply absent here -- main() renders those as insufficient."""
    out = {}
    for app, cfg in apps_registry.items():
        if not cfg.get("enabled"):
            continue
        rows = app_rows_by_app.get(app)
        if not rows:
            continue
        report = sharpness_report(consensus(rows, keep_by_book=True), sharp_market)
        out[app] = {"role": cfg.get("role"), "report": report}
    return out


def recommend_role(current_role, report):
    """target -> anchor when it now prices sharp (anchor_grade); anchor -> target
    when a CONFIDENT re-test (n >= SHARPNESS_MIN_N) says it no longer does. A thin
    sample changes nothing. The registry edit stays a human-reviewed one-liner."""
    if report.get("anchor_grade"):
        return "anchor"
    if report.get("n", 0) >= SHARPNESS_MIN_N:
        return "target"
    return current_role


def report_line(app, current_role, report):
    """One human-readable advisory line for an app. A None report or a sample below
    the trust floor -> 'insufficient live data' (a datacenter-blocked host is
    expected, not a failure). Otherwise: a RECOMMEND flip, or role-stable."""
    if not report or report.get("n", 0) < SHARPNESS_MIN_N:
        n = report.get("n", 0) if report else 0
        return (f"{app}: insufficient live data (n={n} < {SHARPNESS_MIN_N}; "
                f"host blocked or too few overlaps) -- role:{current_role} unchanged")
    rec = recommend_role(current_role, report)
    tail = (f"role:{current_role} stable" if rec == current_role
            else f"RECOMMEND role:{rec} (currently {current_role})")
    return f"{app}: n={report['n']}, median_gap={report['median_gap']} -> {tail}"


def kalshi_report_line(report):
    """One advisory line for Kalshi's sharpness vs the sharp consensus. Kalshi is a
    probability SOURCE (not in edge/apps.py), so there is NO role to flip -- this only
    RECOMMENDS whether to TRUST Kalshi's consensus contribution or HOLD it. A None
    report or a sample below the trust floor -> 'insufficient live data' (a datacenter/
    TLS-blocked Kalshi API is expected on a CI runner, not a failure). Pure formatting:
    no network, no side effects, and it never edits or flips anything."""
    if not report or report.get("n", 0) < SHARPNESS_MIN_N:
        n = report.get("n", 0) if report else 0
        return (f"kalshi: insufficient live data (n={n} < {SHARPNESS_MIN_N}; "
                f"Kalshi API blocked or too few overlaps)")
    verdict = ("RECOMMEND trust (prices sharp)" if report.get("anchor_grade")
               else "RECOMMEND hold (not yet sharp)")
    return f"kalshi: n={report['n']}, median_gap={report['median_gap']} -> {verdict}"


def _cloud_app_rows(leagues):
    """Live book rows per enabled CLOUD app, reusing ev_run_cli's canonical
    app->fetcher mapping (payload_fn fetched ONCE, parse_fn per league) so this can
    never drift from the EV feed. app_book_rows converts DFS props carrying American
    prices into consensus() book rows. Fail-soft at every layer: a dead payload or a
    dead league leaves that app with [] rows -> 'insufficient live data' downstream."""
    from edge.ev_run_cli import CLOUD_APP_FETCHERS
    out = {}
    for af in CLOUD_APP_FETCHERS:
        name = af["name"]
        cfg = APPS.get(name, {})
        if not cfg.get("enabled") or cfg.get("local_only"):
            continue
        try:
            payload = af["payload_fn"]()
        except Exception as e:            # blocked whole-board GET: app is dead
            print(f"resharpen[{name}]: payload DEAD ({e})")
            out[name] = []
            continue
        props = []
        for key, lcfg in leagues:
            try:
                props += af["parse_fn"](payload, key, lcfg)
            except Exception as e:        # one dead league never sinks the app
                print(f"resharpen[{name}][{key}]: DEAD ({e})")
        out[name] = app_book_rows(props)
    return out


def _kalshi_market(sharp_rows_list, leagues):
    """Kalshi's consensus-shaped P(over) market priced over the sharp board's OWN
    (player, prop_type, line) props, so it overlaps the sharp consensus 1:1 for the
    sharpness test. Reuses fetch_kalshi_ladders + kalshi_prob_rows (the SAME code the
    EV feed folds into consensus) so the validation can never drift from the live lane.
    Fail-soft at every layer: no kalshi_series configured, an empty sharp board, a
    blocked/TLS-intercepted Kalshi API, a malformed ladder/row that makes pricing
    throw, or zero priceable overlaps all return {} -> 'insufficient live data'
    downstream, never a crash. The whole fetch->price->consensus body is guarded so
    a single bad rung can't sink the weekly report."""
    from edge.data.kalshi import fetch_kalshi_ladders, kalshi_prob_rows
    series = sorted({s for _, cfg in leagues
                     for s in (cfg.get("kalshi_series") or [])})
    if not series or not sharp_rows_list:
        return {}
    try:
        ladders = fetch_kalshi_ladders(series)
        seen, props = set(), []           # dedupe the sharp board to distinct props to price
        for r in sharp_rows_list:
            sig = (r["player"], r["prop_type"], float(r["line"]))
            if sig in seen:
                continue
            seen.add(sig)
            props.append({"player": r["player"], "prop_type": r["prop_type"], "line": r["line"]})
        krows = kalshi_prob_rows(ladders, props)
        return consensus([], prob_rows=krows) if krows else {}
    except Exception as e:                # blocked API / malformed ladder / bad row: honest empty
        print(f"resharpen[kalshi]: arm DEAD ({e})")
        return {}


def _render_md(today, app_lines, skipped, sharp_ok, kalshi_line):
    """Dated markdown report. Advisory only -- the edge/apps.py role flip stays a
    human-reviewed one-line edit, exactly like the DISPERSION constants."""
    parts = [f"# App sharpness re-classification -- {today}", "",
             "Weekly re-test of each enabled cloud app's live prices against the sharp",
             "consensus (Pinnacle + FanDuel over MLB/WNBA). A RECOMMEND line is ADVISORY",
             "ONLY: the edge/apps.py `role` flip stays a human-reviewed one-line edit, the",
             "same policy as the DISPERSION constants. Nothing here auto-edits the registry.",
             ""]
    if not sharp_ok:
        parts += ["> Sharp consensus was unavailable this run (hosts unreachable), so every",
                  "> app shows insufficient data. Expected on a datacenter-blocked runner --",
                  "> not a failure; a local run fills it in.", ""]
    parts.append("## Apps")
    parts += app_lines or ["- (no enabled cloud apps)"]
    parts += ["", "## Kalshi (probability source -- advisory, no role to flip)",
              f"- {kalshi_line}"]
    if skipped:
        parts += ["", "## Skipped (local-only, no logged-in session in CI)"]
        parts += [f"- {a}" for a in skipped]
    return "\n".join(parts) + "\n"


def main():
    _trust_os_store()
    leagues = active_leagues()
    try:
        sharp_rows_list = sharp_rows()
        sharp_market = consensus(sharp_rows_list)
    except Exception as e:                # every sharp host blocked -> honest empty
        print(f"resharpen: sharp consensus unavailable ({e})")
        sharp_rows_list, sharp_market = [], {}

    app_rows = _cloud_app_rows(leagues)
    result = resharpen(APPS, app_rows, sharp_market) if sharp_market else {}

    # Every enabled CLOUD app gets a line (a recommendation OR insufficient-data);
    # local_only apps are listed as skipped (no logged-in session in CI).
    app_lines = []
    for app, cfg in APPS.items():
        if not cfg.get("enabled") or cfg.get("local_only"):
            continue
        r = result.get(app)
        line = report_line(app, cfg.get("role"), r["report"] if r else None)
        print(line)
        app_lines.append(f"- {line}")
    skipped = sorted(a for a, c in APPS.items()
                     if c.get("enabled") and c.get("local_only"))

    # Kalshi arm (advisory): re-check whether Kalshi still prices sharp over the same
    # board. No role to flip -- Kalshi is a probability source, not a registry app.
    # Fully guarded (like the sharp block above): any failure degrades this one line to
    # "insufficient live data" without sinking the app report already computed.
    try:
        kalshi_market = _kalshi_market(sharp_rows_list, leagues) if sharp_market else {}
        kalshi_report = sharpness_report(kalshi_market, sharp_market) if kalshi_market else None
    except Exception as e:
        print(f"resharpen[kalshi]: arm DEAD ({e})")
        kalshi_report = None
    kalshi_line = kalshi_report_line(kalshi_report)
    print(kalshi_line)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(_ET).strftime("%Y-%m-%d")
    (OUT_DIR / f"sharpness-{today}.md").write_text(
        _render_md(today, app_lines, skipped, bool(sharp_market), kalshi_line),
        encoding="utf-8")
    (OUT_DIR / f"sharpness-{today}.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sharp_consensus_available": bool(sharp_market),
        "skipped_local_only": skipped,
        "apps": result,
        "kalshi": kalshi_report,
    }, indent=1, sort_keys=True), encoding="utf-8")
    print(f"resharpen: {len(result)} app(s) measured, report -> "
          f"{OUT_DIR / ('sharpness-%s.md' % today)}")


if __name__ == "__main__":
    sys.exit(main())
