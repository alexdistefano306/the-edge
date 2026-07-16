"""Application-owned pick-log vocabulary constants (the Key Factors tag sets per league).

History: this module also held the Airtable Metadata-API schema-provisioning helpers
(``ensure_options`` / ``ensure_wnba_enums`` / ...). Those are gone with the Airtable
retirement (spec docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md):
Postgres columns are created once by migrations/0001_pickstore.sql, not provisioned
per-run. The Key-Factors *vocabulary* below stays as an application-owned constant — the
skill doc (the-edge-SKILL-v3.0.md) references these exact tags, and scorecard slices
graded picks by them.

Discipline (unchanged): NEVER rename or remove an existing tag — a rename orphans every
already-logged pick and breaks slice history (see docs/the-edge-runbook.md "Never rename
a Key Factors tag"). Additions are safe.
"""

# Fixed MLB Key Factors vocabulary (the original 12-tag set; formerly clv_fields.KEY_FACTORS).
MLB_KEY_FACTORS = ("platoon", "park", "weather", "opp-pitcher", "opp-lineup-k",
                   "recent-form", "lineup-spot", "rest-workload", "bullpen",
                   "market-signal", "injury-news", "umpire")

# Additive Key Factors tags for the WNBA reasoning layer (skill v3.4, spec Sec 4.3).
WNBA_KEY_FACTORS = ("teammate-out", "minutes", "blowout-spread")

# Additive Key Factors tags for the LoL reasoning layer (skill v3.5, spec
# 2026-07-14-the-edge-lol-model-design.md Sec 4.5).
LOL_KEY_FACTORS = ("kill-share", "kill-environment", "series-format")

# Additive Key Factors tags for the CS2 reasoning layer (skill v3.6, research
# docs/research/2026-07-12-projection-predictors-addendum.md CS2 section). Distinct
# names from LOL_KEY_FACTORS on purpose even though the situational factors rhyme --
# CS2's mechanism differs (an individual KPR tilt, not a team-level kill-environment
# blend), so a shared tag name would blur two different model internals in the Eval
# tab's slice-by-tag view.
CS2_KEY_FACTORS = ("kpr-tilt", "hs-role", "bo-format")

# Additive Key Factors tags for the Tennis reasoning layer (skill v3.7, spec
# docs/superpowers/specs/2026-07-14-the-edge-tennis-model-design.md Sec 8/9).
# `surface-speed` flags a self-sourced surface-transition/ace-multiplier read;
# `elo-anchor` flags a GATE #7 anchor-availability read; `retirement-risk` flags a
# self-sourced withdrawal/injury/void-risk read (GATE #4's line-aware Void rule).
TENNIS_KEY_FACTORS = ("surface-speed", "elo-anchor", "retirement-risk")
