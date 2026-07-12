"""Add missing choices to an existing Airtable singleSelect field (Metadata API),
idempotently — same read-schema/guard pattern as edge/bets_fields.ensure_feed_field.

DEFERRED, per-enable helper (see docs/superpowers/plans/2026-07-12-the-edge-app-adapters.md
Task 10): this is NOT run by any adapter PR. It is invoked once, by hand, when an app+league
combination first becomes bettable — e.g. `ensure_options(..., "Book", ["parlayplay"])` when
ParlayPlay starts pricing a book-backed line, or `ensure_options(..., "Sport", ["CS2"])` when
a new league is added. No live Airtable writes happen anywhere else in this module or its
tests.

Key difference from ensure_feed_field: this PATCHes an EXISTING field's option list rather
than creating a new field. Airtable's Metadata API requires the FULL choices array on update
(it replaces, not merges) — so the existing choices are read back verbatim and only the
missing names are appended before the PATCH, never dropped or rewritten.
"""
import requests


def ensure_options(api_key, base_id, table_id, field, options, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError(
            "Airtable PAT lacks schema.bases:write — add the missing choice(s) via MCP/UI instead")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    table = next((t for t in r.json().get("tables", []) if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    field_def = next((f for f in table.get("fields", []) if f.get("name") == field), None)
    if field_def is None:
        raise RuntimeError(f"field {field!r} not found in table {table_id}")

    existing_choices = field_def.get("options", {}).get("choices", [])
    existing_names = {c["name"] for c in existing_choices}
    missing = [o for o in options if o not in existing_names]
    if not missing:
        return []

    merged_choices = existing_choices + [{"name": o} for o in missing]
    field_id = field_def["id"]
    resp = http.patch(
        f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields/{field_id}",
        headers=headers, json={"options": {"choices": merged_choices}}, timeout=30)
    if resp.status_code >= 300:
        raise RuntimeError(f"field option update failed ({resp.status_code}): {field}")
    return missing
