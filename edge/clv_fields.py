"""Self-provision the CLV + learning-loop provenance fields on the Picks table via Airtable's Metadata API.
Idempotent: reads the schema and creates only what's missing, so the nightly job can
call it unconditionally. Needs a PAT with schema.bases:write scope."""
import requests

CLV_FIELDS = [
    {"name": "Closing Line", "type": "number", "options": {"precision": 1}},
    {"name": "CLV", "type": "number", "options": {"precision": 1}},
    {"name": "Closing Captured At", "type": "singleLineText"},
]

# Fixed Key Factors vocabulary. NEVER rename an existing tag — renames orphan every
# already-logged pick and break slice history. Add tags only when a new data ingestor
# lands (additions are safe).
KEY_FACTORS = ["platoon", "park", "weather", "opp-pitcher", "opp-lineup-k", "recent-form",
               "lineup-spot", "rest-workload", "bullpen", "market-signal", "injury-news",
               "umpire"]

# Learning-loop provenance (spec 2026-07-02-the-edge-learning-loop-design.md).
# First four are written by the skill at pick time; last two are backfilled nightly.
PROVENANCE_FIELDS = [
    {"name": "Edge Type", "type": "singleSelect",
     "options": {"choices": [{"name": n} for n in
                 ["Structural", "Situational", "Statistical", "Market", "Other"]]}},
    {"name": "Key Factors", "type": "multipleSelects",
     "options": {"choices": [{"name": n} for n in KEY_FACTORS]}},
    {"name": "Reasoning", "type": "multilineText"},
    {"name": "Blind Projection", "type": "number", "options": {"precision": 2}},
    {"name": "Model P(over)", "type": "number", "options": {"precision": 2}},
    {"name": "Baseline Lean", "type": "singleSelect",
     "options": {"choices": [{"name": "Over"}, {"name": "Under"}]}},
]

# Skill decision-data (learning-loop PR-3): structured decision fields the skill logs per pick.
DECISION_FIELDS = [
    {"name": "Reveal Delta", "type": "number", "options": {"precision": 2}},
    {"name": "Model Agreement", "type": "singleSelect",
     "options": {"choices": [{"name": "agrees"}, {"name": "disagrees"}, {"name": "no_model"}]}},
    {"name": "Data Gaps Hit", "type": "singleLineText"},
]


def _read_table_fields(api_key, base_id, table_id, http=requests):
    """The table's fields list via the Metadata API schema read. Shared by the
    provisioners here and edge/clv_run_cli's decision-field-ID lookup."""
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError(
            "Airtable PAT lacks schema.bases:write — add the scope at airtable.com/create/tokens, "
            "or create the fields via the Airtable MCP/UI (see CLV_FIELDS + PROVENANCE_FIELDS in edge/clv_fields.py)")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    tables = r.json().get("tables", [])
    table = next((t for t in tables if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    return table.get("fields", [])


def _ensure(api_key, base_id, table_id, specs, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    existing = {f["name"] for f in _read_table_fields(api_key, base_id, table_id, http)}
    created = []
    for spec in specs:
        if spec["name"] in existing:
            continue
        resp = http.post(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields",
                         headers=headers, json=spec, timeout=30)
        if resp.status_code >= 300:
            raise RuntimeError(f"field create failed ({resp.status_code}): {spec['name']}")
        created.append(spec["name"])
    return created


def ensure_clv_fields(api_key, base_id, table_id, http=requests):
    return _ensure(api_key, base_id, table_id, CLV_FIELDS + PROVENANCE_FIELDS, http)


def ensure_decision_fields(api_key, base_id, table_id, http=requests):
    return _ensure(api_key, base_id, table_id, DECISION_FIELDS, http)
