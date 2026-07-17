"""One-time importer: an Airtable **UI-exported** CSV -> the Supabase picks/bets table
(spec docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md §6).

Airtable history is exported from the UI as CSV (no API — this sidesteps the exhausted
API-call cap that motivated the whole migration). The CSV's headers are the Airtable
*display names* ("Player", "Prop Type", "Confidence %", ...); this script maps them to the
Postgres columns (reusing edge.pick_store's column maps), coerces types (numbers, the
`key_factors` multi-select -> a Postgres text[], the bets `legs` JSON blob -> jsonb,
blanks -> NULL), and inserts each row via the same PostgREST transport the crons use.

If you don't care about historical rows, skip this entirely — the store starts fresh.

Usage:
    # dry-run: print what WOULD be inserted, touch nothing
    python scripts/import_airtable_csv.py --table picks --csv picks_export.csv --dry-run

    # real import (needs SUPABASE_URL + SUPABASE_KEY)
    python scripts/import_airtable_csv.py --table picks --csv picks_export.csv
    python scripts/import_airtable_csv.py --table bets  --csv bets_export.csv
"""
import argparse
import csv
import json
import sys

from edge.pick_store import (
    PICKS_COLUMNS, BETS_COLUMNS, SupabaseRest,
)

# Columns whose CSV text must become a number (blank -> None).
_NUMERIC = {
    "picks": {"line", "confidence_pct", "edge_score", "odds", "actual_value",
              "blind_projection", "reveal_delta", "model_p_over", "closing_line", "clv"},
    "bets": {"size", "stake", "multiplier", "potential_payout", "hits", "actual_pl"},
}
_TABLE_COLUMNS = {"picks": PICKS_COLUMNS, "bets": BETS_COLUMNS}


def _num(text):
    """CSV cell -> int/float/None. Airtable numbers may carry commas or a trailing %."""
    s = (text or "").strip().replace(",", "").rstrip("%").strip()
    if not s:
        return None
    f = float(s)
    return int(f) if f.is_integer() else f


def row_to_columns(csv_row, table):
    """One CSV row (display-name -> cell) -> a column-keyed dict for PostgREST. Blank
    cells are dropped (so Postgres defaults / NULLs apply); the `key_factors` multi-select
    and the bets `legs` JSON blob are decoded to their real Postgres types."""
    columns = _TABLE_COLUMNS[table]
    numeric = _NUMERIC[table]
    out = {}
    for header, cell in csv_row.items():
        name = (header or "").strip()
        col = columns.get(name)
        if col is None:
            continue  # ignore stray/computed columns not in the schema
        val = (cell or "").strip()
        if val == "":
            continue
        if col == "key_factors":
            out[col] = [t.strip() for t in val.split(",") if t.strip()]
        elif col == "legs":
            out[col] = json.loads(val)
        elif col in numeric:
            out[col] = _num(val)
        else:
            out[col] = val
    return out


def import_csv(path, table, rest=None, dry_run=False):
    """Import every row of `path` into `table`. Returns the count imported (or that
    would be, on a dry run)."""
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = [row_to_columns(r, table) for r in csv.DictReader(f)]

    if dry_run:
        for r in rows:
            print(json.dumps(r, default=str))
        print(f"[dry-run] {len(rows)} {table} rows parsed (nothing written)")
        return len(rows)

    if rest is None:
        rest = SupabaseRest.from_env()
    for i, r in enumerate(rows, 1):
        rest.insert(table, r)
        if i % 50 == 0:
            print(f"  ...{i}/{len(rows)}")
    print(f"Imported {len(rows)} rows into {table}")
    return len(rows)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--table", required=True, choices=("picks", "bets"))
    ap.add_argument("--csv", required=True, help="path to the Airtable UI CSV export")
    ap.add_argument("--dry-run", action="store_true",
                    help="parse + print only; write nothing")
    args = ap.parse_args()
    import_csv(args.csv, args.table, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
