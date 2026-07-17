"""Log skill picks to Supabase from Claude Code (the no-MCP write path).

The-edge skill, run in Claude Code rather than Claude Desktop, cannot reach the Supabase
MCP. This CLI is the equivalent write path: it reads a JSON array of picks (keys are the
snake_case Postgres columns from migrations/0001_pickstore.sql) and inserts each into the
`picks` table via PostgREST, reusing the same edge.pick_store transport the crons use.

Credentials come from a git-ignored `.env` at the repo root (SUPABASE_URL + SUPABASE_KEY)
so the service key never lands in shell history or the repo. Anything already in the
environment (e.g. the CI-set secrets) wins over `.env`.

Usage:
    python scripts/log_picks.py picks.json            # insert
    python scripts/log_picks.py picks.json --dry-run  # validate + preview, write nothing
    cat picks.json | python scripts/log_picks.py -    # read from stdin

Each pick MUST carry the core identity fields plus the seven provenance/decision fields the
skill contract requires on EVERY pick (edge_type, key_factors, reasoning, blind_projection,
reveal_delta, model_agreement, data_gaps_hit). A pick missing any required field, or
carrying a column name not in the schema, is rejected loudly — a typo fails the run instead
of silently dropping data. `key_factors` is a JSON array (maps to the Postgres text[]);
never send `model_p_over` / `baseline_lean` / `closing_line` / `clv` / `closing_captured_at`
(the CLV cron owns those). `result` defaults to "Pending" and `model_version` to "v3.8".
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from edge.pick_store import PICKS_COLUMNS, SupabaseRest  # noqa: E402

# Columns the CLV cron backfills — never accept them from a skill-authored pick.
_CRON_OWNED = {"model_p_over", "baseline_lean", "closing_line", "clv", "closing_captured_at"}
ALLOWED = set(PICKS_COLUMNS.values()) - _CRON_OWNED
REQUIRED = [
    "player", "sport", "prop_type", "line", "direction",
    "bet_status", "edge_type", "key_factors", "reasoning",
    "blind_projection", "reveal_delta", "model_agreement", "data_gaps_hit",
]


def load_env(path):
    """Minimal `.env` reader -> os.environ (no python-dotenv dependency). KEY=VALUE lines;
    blanks and `#` comments skipped; surrounding quotes stripped. Uses setdefault so a value
    already in the real environment (CI secrets) is never overwritten."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def validate(pick, idx):
    """Raise ValueError with a human-locating message if a pick is unloggable."""
    errs = []
    unknown = set(pick) - set(PICKS_COLUMNS.values())
    if unknown:
        errs.append(f"unknown column(s) {sorted(unknown)}")
    cron = set(pick) & _CRON_OWNED
    if cron:
        errs.append(f"cron-owned column(s) must not be set here: {sorted(cron)}")
    for f in REQUIRED:
        # data_gaps_hit may legitimately be "" (no gaps); the rest must be non-empty.
        if f == "data_gaps_hit":
            if pick.get(f) is None:
                errs.append("missing required field: data_gaps_hit (use \"\" for none)")
        elif pick.get(f) in (None, ""):
            errs.append(f"missing required field: {f}")
    if "key_factors" in pick and not isinstance(pick["key_factors"], list):
        errs.append("key_factors must be a JSON array")
    if errs:
        who = f"{pick.get('player', '?')} {pick.get('prop_type', '?')}"
        raise ValueError(f"pick #{idx} ({who}): " + "; ".join(errs))


def prepare(picks):
    """Apply defaults + validate the whole batch; raises on the first bad pick so nothing
    is written when any pick is malformed (all-or-nothing intake)."""
    for i, p in enumerate(picks):
        p.setdefault("result", "Pending")
        p.setdefault("model_version", "v3.8")
        validate(p, i)
    return picks


def main(argv):
    dry = "--dry-run" in argv
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    src = args[0]
    raw = sys.stdin.read() if src == "-" else open(src, encoding="utf-8").read()
    parsed = json.loads(raw)
    picks = [parsed] if isinstance(parsed, dict) else list(parsed)

    prepare(picks)

    if dry:
        print(f"[dry-run] {len(picks)} pick(s) valid — nothing written:")
        for p in picks:
            print(f"  - {p['player']} {p['prop_type']} {p['direction']} "
                  f"{p['line']} [{p['bet_status']}]")
        return 0

    load_env(os.path.join(os.path.dirname(__file__), os.pardir, ".env"))
    # Honor the OS/Avast trust store for TLS so a locally-intercepted cert chain doesn't
    # SSL-block the write (same convention as edge/calib_run_cli.py). Best-effort: a no-op
    # in CI, where truststore isn't installed and the default chain already verifies.
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001 - truststore is best-effort; this path is local-only
        pass
    rest = SupabaseRest.from_env()
    logged = []
    for p in picks:
        rec = rest.insert("picks", p)
        logged.append(rec.get("id"))
        print(f"  logged {p['player']} {p['prop_type']} -> id {rec.get('id')}")
    print(f"{len(logged)} pick(s) logged to Supabase.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
