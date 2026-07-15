"""Add missing choices to an existing Airtable singleSelect field (Metadata API),
idempotently — same read-schema/guard pattern as edge/bets_fields.ensure_feed_field.

DEFERRED, per-enable helper (see docs/superpowers/plans/2026-07-12-the-edge-app-adapters.md
Task 10): this is NOT run by any adapter PR. It is invoked once, by hand, when an app+league
combination first becomes bettable — e.g. `ensure_options(..., "Book", ["parlayplay"])` when
ParlayPlay starts pricing a book-backed line, or `ensure_options(..., "Sport", ["CS2"])` when
a new league is added. No live Airtable writes happen anywhere else in this module or its
tests — `ensure_wnba_enums` and `ensure_lol_enums` below are the same by-hand contract, not a
function any CLI/CI job calls automatically.

Key difference from ensure_feed_field: this PATCHes an EXISTING field's option list rather
than creating a new field. Airtable's Metadata API requires the FULL choices array on update
(it replaces, not merges) — so the existing choices are read back verbatim and only the
missing names are appended before the PATCH, never dropped or rewritten.
"""
import requests

from edge.projection.wnba import PROJECTABLE as WNBA_PROP_TYPES
from edge.projection.lol import PROJECTABLE as LOL_PROP_TYPES
from edge.projection.cs2 import PROJECTABLE as CS2_PROP_TYPES
from edge.projection.tennis import PROJECTABLE as TENNIS_PROP_TYPES

# Additive Key Factors tags for the WNBA reasoning layer (skill v3.4, spec Sec 4.3).
# Never rename/remove an existing tag here or elsewhere -- see docs/the-edge-runbook.md
# "Never rename a Key Factors tag (it orphans history)."
WNBA_KEY_FACTORS = ("teammate-out", "minutes", "blowout-spread")

# Additive Key Factors tags for the LoL reasoning layer (skill v3.5, spec
# 2026-07-14-the-edge-lol-model-design.md Sec 4.5). Never rename/remove an existing
# tag here or elsewhere -- same "never rename a Key Factors tag" discipline as above.
LOL_KEY_FACTORS = ("kill-share", "kill-environment", "series-format")

# Additive Key Factors tags for the CS2 reasoning layer (skill v3.6, research
# docs/research/2026-07-12-projection-predictors-addendum.md CS2 section). Never
# rename/remove an existing tag here or elsewhere -- same discipline as above. Distinct
# names from LOL_KEY_FACTORS on purpose even though the underlying situational factors
# rhyme (win-probability tilt, role/share read, format confirmation) -- CS2's mechanism
# differs (an individual KPR tilt, not a team-level kill-environment blend), so a shared
# tag name would blur two different model internals in the Eval tab's slice-by-tag view.
CS2_KEY_FACTORS = ("kpr-tilt", "hs-role", "bo-format")

# Additive Key Factors tags for the Tennis reasoning layer (skill v3.7, spec
# docs/superpowers/specs/2026-07-14-the-edge-tennis-model-design.md Sec 8/9). Never
# rename/remove an existing tag here or elsewhere -- same discipline as above.
# `surface-speed` flags a self-sourced surface-transition/ace-multiplier read;
# `elo-anchor` flags a GATE #7 anchor-availability read (the match either has one
# or the enricher already skipped the prop -- this tags a reasoning-layer note
# about the anchored match-win read, not the anchor's mere presence); `retirement-
# risk` flags a self-sourced withdrawal/injury/void-risk read (GATE #4's line-aware
# Void rule).
TENNIS_KEY_FACTORS = ("surface-speed", "elo-anchor", "retirement-risk")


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


def ensure_wnba_enums(api_key, base_id, table_id, http=requests):
    """Idempotently add the WNBA slice's enum options to the Picks table (spec Sec 4.3 /
    Sec 4.2.3): Sport gains `WNBA`; Prop Type gains the WNBA verbatim strings (sourced
    straight from `edge.projection.wnba.PROJECTABLE` so the Airtable vocabulary can never
    drift from what the model actually emits); Key Factors gains the three ADDITIVE tags
    (`teammate-out`, `minutes`, `blowout-spread`). Every call goes through `ensure_options`,
    so existing choices — every other league, prop type, and tag — are read back and
    preserved verbatim; nothing is ever renamed or dropped.

    Returns `{field_name: [names actually added]}` (empty list per field when already
    present — safe to re-run any number of times).

    By-hand only: nothing else in this codebase calls this function, so importing or
    testing this module never touches live Airtable (same DEFERRED contract as
    `ensure_options`). Run it once, with a real `AIRTABLE_API_KEY`, e.g.:

        python -c "
    import os
    from edge.airtable import BASE_ID, TABLE_ID
    from edge.app_enums import ensure_wnba_enums
    print(ensure_wnba_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
    """
    return {
        "Sport": ensure_options(api_key, base_id, table_id, "Sport", ["WNBA"], http=http),
        "Prop Type": ensure_options(api_key, base_id, table_id, "Prop Type",
                                     sorted(WNBA_PROP_TYPES), http=http),
        "Key Factors": ensure_options(api_key, base_id, table_id, "Key Factors",
                                       list(WNBA_KEY_FACTORS), http=http),
    }


def ensure_lol_enums(api_key, base_id, table_id, http=requests):
    """Idempotently add the LoL slice's enum options to the Picks table (spec
    2026-07-14-the-edge-lol-model-design.md Sec 4.5): Sport gains `LoL`; Prop Type
    gains the three canonical LoL market strings, sourced straight from
    `edge.projection.lol.PROJECTABLE` (`"Kills (Maps 1-2)"`, `"Kills (Map 1)"`,
    `"Assists (Maps 1-2)"`) so the Airtable vocabulary can never drift from what the
    model actually emits; Key Factors gains three ADDITIVE tags (`kill-share`,
    `kill-environment`, `series-format`). Every call goes through `ensure_options`,
    so existing choices -- every other league, prop type, and tag -- are read back
    and preserved verbatim; nothing is ever renamed or dropped.

    Returns `{field_name: [names actually added]}` (empty list per field when already
    present -- safe to re-run any number of times).

    By-hand only: nothing else in this codebase calls this function, so importing or
    testing this module never touches live Airtable (same DEFERRED contract as
    `ensure_options` / `ensure_wnba_enums`). Run it once, with a real
    `AIRTABLE_API_KEY`, e.g.:

        python -c "
    import os
    from edge.airtable import BASE_ID, TABLE_ID
    from edge.app_enums import ensure_lol_enums
    print(ensure_lol_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
    """
    return {
        "Sport": ensure_options(api_key, base_id, table_id, "Sport", ["LoL"], http=http),
        "Prop Type": ensure_options(api_key, base_id, table_id, "Prop Type",
                                     sorted(LOL_PROP_TYPES), http=http),
        "Key Factors": ensure_options(api_key, base_id, table_id, "Key Factors",
                                       list(LOL_KEY_FACTORS), http=http),
    }


def ensure_cs2_enums(api_key, base_id, table_id, http=requests):
    """Idempotently add the CS2 slice's enum options to the Picks table (skill v3.6,
    research docs/research/2026-07-12-projection-predictors-addendum.md CS2 section):
    Sport gains `CS2`; Prop Type gains the three canonical CS2 market strings, sourced
    straight from `edge.projection.cs2.PROJECTABLE` (`"Kills (Map 1)"`, `"Kills (Maps
    1-2)"`, `"Headshots (Maps 1-2)"`) so the Airtable vocabulary can never drift from
    what the model actually emits; Key Factors gains three ADDITIVE tags (`kpr-tilt`,
    `hs-role`, `bo-format`). Every call goes through `ensure_options`, so existing
    choices -- every other league, prop type, and tag -- are read back and preserved
    verbatim; nothing is ever renamed or dropped.

    Note: CS2's "Kills (Map 1)" / "Kills (Maps 1-2)" Prop Type strings are the SAME
    canonical text LoL's PROJECTABLE emits (edge/lines.py's DISPERSION comment documents
    this cross-league string collision -- each league still calibrates its own dispersion
    `c` separately via `dispersion_c(prop_type, league)`). If `ensure_lol_enums` already
    ran, those two strings are already present on the Prop Type field, so this call's
    `added["Prop Type"]` will only report `"Headshots (Maps 1-2)"` as new -- expected
    behavior, not a bug, since Prop Type is one shared vocabulary across every sport.

    Returns `{field_name: [names actually added]}` (empty list per field when already
    present -- safe to re-run any number of times).

    By-hand only: nothing else in this codebase calls this function, so importing or
    testing this module never touches live Airtable (same DEFERRED contract as
    `ensure_options` / `ensure_wnba_enums` / `ensure_lol_enums`). Run it once, with a
    real `AIRTABLE_API_KEY`, e.g.:

        python -c "
    import os
    from edge.airtable import BASE_ID, TABLE_ID
    from edge.app_enums import ensure_cs2_enums
    print(ensure_cs2_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
    """
    return {
        "Sport": ensure_options(api_key, base_id, table_id, "Sport", ["CS2"], http=http),
        "Prop Type": ensure_options(api_key, base_id, table_id, "Prop Type",
                                     sorted(CS2_PROP_TYPES), http=http),
        "Key Factors": ensure_options(api_key, base_id, table_id, "Key Factors",
                                       list(CS2_KEY_FACTORS), http=http),
    }


def ensure_tennis_enums(api_key, base_id, table_id, http=requests):
    """Idempotently add the Tennis slice's enum options to the Picks table (skill v3.7,
    docs/superpowers/specs/2026-07-14-the-edge-tennis-model-design.md Sec 8/9): Sport gains
    `Tennis`; Prop Type gains the seven canonical Tennis market strings, sourced straight
    from `edge.projection.tennis.PROJECTABLE` (`"Total Games"`, `"Games Won"`, `"Total
    Sets"`, `"Sets Won"`, `"Aces"`, `"Double Faults"`, `"Break Points Won"`) so the Airtable
    vocabulary can never drift from what the model actually emits; Key Factors gains three
    ADDITIVE tags (`surface-speed`, `elo-anchor`, `retirement-risk`). Every call goes through
    `ensure_options`, so existing choices -- every other league, prop type, and tag -- are
    read back and preserved verbatim; nothing is ever renamed or dropped.

    Unlike CS2's Prop Type strings, Tennis's seven canonical strings are NOT shared with any
    other league already provisioned (no cross-league string collision the way CS2/LoL share
    "Kills (Map 1)" / "Kills (Maps 1-2)") -- every string this call adds is genuinely new to
    the Prop Type field on a first run.

    Returns `{field_name: [names actually added]}` (empty list per field when already
    present -- safe to re-run any number of times).

    By-hand only: nothing else in this codebase calls this function, so importing or
    testing this module never touches live Airtable (same DEFERRED contract as
    `ensure_options` / `ensure_wnba_enums` / `ensure_lol_enums` / `ensure_cs2_enums`). Run it
    once, with a real `AIRTABLE_API_KEY`, e.g.:

        python -c "
    import os
    from edge.airtable import BASE_ID, TABLE_ID
    from edge.app_enums import ensure_tennis_enums
    print(ensure_tennis_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
    """
    return {
        "Sport": ensure_options(api_key, base_id, table_id, "Sport", ["Tennis"], http=http),
        "Prop Type": ensure_options(api_key, base_id, table_id, "Prop Type",
                                     sorted(TENNIS_PROP_TYPES), http=http),
        "Key Factors": ensure_options(api_key, base_id, table_id, "Key Factors",
                                       list(TENNIS_KEY_FACTORS), http=http),
    }
