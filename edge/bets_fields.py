"""Provision the Feed attribution field on the Bets table (Metadata API, idempotent —
same pattern as clv_fields). Feed separates the three betting streams' P/L forever:
reasoning (Builder default), market-ev (Feed 2), live-ev (Feed 3, reserved)."""
import requests

FEED_FIELD = {"name": "Feed", "type": "singleSelect",
              "options": {"choices": [{"name": "reasoning"},
                                      {"name": "market-ev"},
                                      {"name": "live-ev"}]}}


def ensure_feed_field(api_key, base_id, table_id, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError("Airtable PAT lacks schema.bases:write — create the Feed "
                           "singleSelect (reasoning/market-ev/live-ev) via MCP/UI instead")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    table = next((t for t in r.json().get("tables", []) if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    if any(f["name"] == "Feed" for f in table.get("fields", [])):
        return []
    resp = http.post(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields",
                     headers=headers, json=FEED_FIELD, timeout=30)
    if resp.status_code >= 300:
        raise RuntimeError(f"field create failed ({resp.status_code}): Feed")
    return ["Feed"]
