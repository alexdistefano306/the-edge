"""CLI: pull the LoL historical match cache LOCALLY (residential IP), Build: lol-pull.

Run:  python -m edge.lol_pull_cli [--source cargo|oe] [--since YYYY-MM-DD]

The LoL projection model needs a populated cache/lol/matches_<source>.json to price
props, but the cloud scan runs on a datacenter IP where Leaguepedia Cargo is
rate-limited and Oracle's Elixir's Drive export is quota-blocked — so this pull is
RESIDENTIAL-ONLY (same LOCAL-ONLY posture as every other fetcher here). Run it on
your own machine, then `node scripts/publish-lol-cache.mjs` to push the cache to
Vercel Blob; the cloud scan restores it via `python -m edge.lol_cache_cli restore`.

TLS: injects truststore first (Avast Web Shield MITMs some hosts on the dev box),
same convention as edge/calib_run_cli.py. edge.data.lol.matches() is itself
fail-soft (it falls back to the last cache on any live-fetch failure and never
raises), so this CLI just runs it and reports what actually landed on disk.
"""
import argparse
import sys

from edge.data import lol as lol_data
from edge.scan import _lol_since


def _trust_os_store():
    """Route Python TLS through the OS cert store so AV HTTPS-scanning doesn't
    SSL-block Cargo/OE. No-op in CI where truststore isn't installed — mirrors
    edge/calib_run_cli.py._trust_os_store."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass


def main(argv=None):
    _trust_os_store()
    ap = argparse.ArgumentParser(prog="lol_pull_cli")
    ap.add_argument("--source", choices=["cargo", "oe"], default="cargo",
                    help="historical source: Leaguepedia Cargo (default) or "
                         "Oracle's Elixir")
    ap.add_argument("--since", default=None,
                    help="lookback start 'YYYY-MM-DD' (default: edge.scan."
                         "_lol_since(), the same season lookback the scan uses)")
    args = ap.parse_args(argv)

    since = args.since or _lol_since()
    print(f"[lol-pull] source={args.source} since={since} — fetching "
          f"(residential IP; live-fetch failures fall back to the last cache)...")
    rows = lol_data.matches(since, source=args.source)
    path = lol_data._cache_path(args.source)
    print(f"[lol-pull] {len(rows)} matches cached -> {path}")
    if not rows:
        print("[lol-pull] WARNING: 0 rows — the live fetch failed AND there is no "
              "prior cache (or the source returned nothing). Nothing to publish "
              "yet; check connectivity / rate limiting and re-run.")
    else:
        print("[lol-pull] next: node scripts/publish-lol-cache.mjs  "
              "(publishes cache/lol/matches_*.json to Blob for the cloud scan)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
