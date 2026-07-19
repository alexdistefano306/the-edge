"""CLI: restore the LoL match cache from Vercel Blob before the cloud scan.

Run:  python -m edge.lol_cache_cli restore
      (wired into .github/workflows/scan.yml between the deps install and the scan)

The historical LoL pull (edge.data.lol.matches) is RESIDENTIAL-ONLY — the cloud
runner's datacenter IP is rate-limited by Leaguepedia Cargo and quota-blocked by
Oracle's Elixir. The user pulls locally (python -m edge.lol_pull_cli) and publishes
the cache to Blob (scripts/publish-lol-cache.mjs); this CLI downloads those blobs
into cache/lol/ so the scan's LoL enricher has player history to price against.

FAIL-SOFT IS MANDATORY: no BLOB_READ_WRITE_TOKEN, no blobs under lol/, or ANY
exception -> print one line and return 0. `restore()` NEVER raises and NEVER exits
nonzero. A missing or broken LoL cache must leave the scan EXACTLY as it is today
(LoL projectable=0, scan continues) — belt-and-suspenders with the workflow step's
own `continue-on-error: true`.
"""
import argparse
import os
import sys

import requests

from edge.clv_run_cli import list_snapshot_paths
from edge.data import lol as lol_data

BLOB_PREFIX = "lol/"


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning doesn't
    SSL-block *.vercel-storage.com. No-op in CI (truststore absent) — mirrors
    edge/calib_run_cli.py._trust_os_store."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def restore():
    """Download every blob under lol/ into cache/lol/<basename>. FULLY fail-soft:
    returns 0 on success AND on every failure mode (no token, no blobs, a network
    or write error, even a truststore/import hiccup). NEVER raises. The entire body
    is wrapped in try/except by design — a broken LoL cache must never break the
    scan."""
    try:
        _trust_os_store()

        token = os.environ.get("BLOB_READ_WRITE_TOKEN")
        if not token:
            print("[lol-restore] no BLOB_READ_WRITE_TOKEN — no LoL cache to "
                  "restore (skipping)")
            return 0

        by_path = list_snapshot_paths(token, prefix=BLOB_PREFIX)
        if not by_path:
            print("[lol-restore] no blobs under lol/ — no LoL cache to restore "
                  "(skipping)")
            return 0

        cache_dir = lol_data.CACHE_DIR
        os.makedirs(cache_dir, exist_ok=True)
        restored = 0
        for pathname, url in by_path.items():
            basename = os.path.basename(pathname)
            if not basename:
                continue  # e.g. the "lol/" folder marker — nothing to write
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            dest = os.path.join(cache_dir, basename)
            with open(dest, "wb") as fh:
                fh.write(resp.content)
            print(f"[lol-restore] restored {pathname} -> {dest} "
                  f"({len(resp.content)} bytes)")
            restored += 1
        print(f"[lol-restore] {restored} cache file(s) restored")
        return 0
    except Exception as exc:  # noqa: BLE001 - MANDATORY fail-soft: never break the scan
        print(f"[lol-restore] no LoL cache to restore "
              f"({type(exc).__name__}: {exc}) — skipping")
        return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lol_cache_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("restore",
                   help="download the LoL match cache from Blob (fail-soft no-op "
                        "when there's nothing to restore)")
    args = ap.parse_args(argv)
    if args.cmd == "restore":
        return restore()
    return 0


if __name__ == "__main__":
    sys.exit(main())
