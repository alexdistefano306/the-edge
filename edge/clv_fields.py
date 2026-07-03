"""Self-provision the three CLV fields on the Picks table via Airtable's Metadata API.
Idempotent: reads the schema and creates only what's missing, so the nightly job can
call it unconditionally. Needs a PAT with schema.bases:write scope."""
import requests

CLV_FIELDS = [
    {"name": "Closing Line", "type": "number", "options": {"precision": 1}},
    {"name": "CLV", "type": "number", "options": {"precision": 1}},
    {"name": "Closing Captured At", "type": "singleLineText"},
]


def ensure_clv_fields(api_key, base_id, table_id, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError(
            "Airtable PAT lacks schema.bases:write — add the scope at airtable.com/create/tokens, "
            "or create the 3 fields via the Airtable MCP/UI: Closing Line (number, precision 1), "
            "CLV (number, precision 1), Closing Captured At (single line text)")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    tables = r.json().get("tables", [])
    table = next((t for t in tables if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    existing = {f["name"] for f in table.get("fields", [])}
    created = []
    for spec in CLV_FIELDS:
        if spec["name"] in existing:
            continue
        resp = http.post(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields",
                         headers=headers, json=spec, timeout=30)
        if resp.status_code >= 300:
            raise RuntimeError(f"field create failed ({resp.status_code}): {spec['name']}")
        created.append(spec["name"])
    return created
