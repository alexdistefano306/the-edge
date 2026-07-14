# The Edge v3.4 — WNBA Skill Upload Checklist

One-time steps to make skill v3.4 (WNBA reasoning layer) live after this PR merges.
Do these in order; each one gates the next.

---

## 1. Confirm the WNBA Airtable enums

The Picks table (`appZnLemex9T5mqfj` / `tblOW46BXyD7XyNlF`) needs three ADDITIVE option
sets before the skill can log a WNBA pick. Check first — they may already be there:

- **Sport** (singleSelect) has a `WNBA` choice.
- **Prop Type** (singleSelect) has all nine WNBA strings: `Points`, `Rebounds`,
  `Assists`, `3-Pointers Made`, `Pts+Rebs+Asts`, `Pts+Rebs`, `Pts+Asts`, `Rebs+Asts`,
  `Fantasy Score`.
- **Key Factors** (multipleSelects) has `teammate-out`, `minutes`, `blowout-spread`
  alongside the existing MLB tags (untouched — never renamed).

**If any are missing**, add them with the by-hand helper (requires a real
`AIRTABLE_API_KEY` with `schema.bases:write`; this makes a live Airtable write —
run it yourself, nothing in CI/automation calls it):

```
python -c "
import os
from edge.airtable import BASE_ID, TABLE_ID
from edge.app_enums import ensure_wnba_enums
print(ensure_wnba_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
```

It's additive and idempotent — re-running it is safe and reports `[]` for any field
that's already up to date. If the PAT lacks `schema.bases:write`, it raises a clear
error; add the three option sets by hand via the Airtable UI instead (Sport / Prop
Type / Key Factors → edit field → add the missing choices — do not remove or rename
any existing choice).

## 2. Rebuild and upload the skill bundle

The repo already carries the rebuilt bundle (`the-edge.skill`, built by
`scripts/build_skill.py` from `the-edge-SKILL-v3.0.md`, sole entry
`the-edge/SKILL.md`). If you've pulled this PR, you already have it — otherwise
rebuild it yourself:

```
python scripts/build_skill.py
```

Then, in **Claude Desktop**: open the skill UI and drag `the-edge.skill` in (the same
flow that installed v3.3) to re-upload / replace the installed skill.

## 3. Pre-flight: confirm the live skill is v3.4

In Claude Desktop, run `/the-edge` and confirm the banner reads **v3.4**. If it still
shows v3.3 or earlier, the upload didn't take — repeat step 2 and re-check. (Mirrors
the existing one-time pre-flight in `docs/the-edge-runbook.md`.)

## 4. First-party confirm the live WNBA PrizePicks Fantasy Score board

Before trusting any **Fantasy Score** pick's settlement grading (spec §8 — "PP Fantasy
Score: confirm the live WNBA PP board formula first-party before any Fantasy-Score
prop is settlement-graded"):

1. Open the live PrizePicks app/site and pull up an actual WNBA Fantasy Score prop.
2. Confirm PrizePicks' stated formula matches the model's:
   `1·PTS + 1.2·REB + 1.5·AST + 3·STL + 3·BLK − 1·TO` (OT included).
3. If it matches — Fantasy Score picks are safe to settlement-grade going forward.
4. If it **doesn't** match — do not auto-grade Fantasy Score picks; flag it and update
   `edge/projection/wnba.py`'s `FANTASY_FORMULA` (and this checklist) before trusting
   any Fantasy Score settlement.

This is a one-time confirm, not a recurring step — repeat only if PrizePicks changes
its stated formula.

---

## v3.5 addendum — LoL enums + re-upload

The same one-time flow above applies again for skill v3.5 (LoL reasoning layer). Do
these in order after this PR merges; steps 1-4 above (WNBA) do NOT need to be
repeated if already done.

### 1. Confirm the LoL Airtable enums

The Picks table needs three ADDITIVE option sets before the skill can log a LoL
pick. Check first — they may already be there:

- **Sport** (singleSelect) has a `LoL` choice.
- **Prop Type** (singleSelect) has all three LoL strings: `Kills (Maps 1-2)`,
  `Kills (Map 1)`, `Assists (Maps 1-2)`.
- **Key Factors** (multipleSelects) has `kill-share`, `kill-environment`,
  `series-format` alongside the existing MLB/WNBA tags (untouched — never renamed).

**If any are missing**, add them with the by-hand helper (requires a real
`AIRTABLE_API_KEY` with `schema.bases:write`; this makes a live Airtable write —
run it yourself, nothing in CI/automation calls it):

```
python -c "
import os
from edge.airtable import BASE_ID, TABLE_ID
from edge.app_enums import ensure_lol_enums
print(ensure_lol_enums(os.environ['AIRTABLE_API_KEY'], BASE_ID, TABLE_ID))"
```

It's additive and idempotent — re-running it is safe and reports `[]` for any field
that's already up to date. If the PAT lacks `schema.bases:write`, add the three
option sets by hand via the Airtable UI instead (do not remove or rename any
existing choice).

### 2. Rebuild and re-upload the skill bundle

```
python scripts/build_skill.py
python scripts/build_skill.py --check
```

Then, in **Claude Desktop**: open the skill UI and drag the rebuilt `the-edge.skill`
in to re-upload / replace the installed skill.

### 3. Pre-flight: confirm the live skill is v3.5

In Claude Desktop, run `/the-edge` and confirm the banner reads **v3.5**. If it
still shows v3.4 or earlier, the upload didn't take — repeat step 2 and re-check.

### 4. Known v1 LoL limitation (not a re-upload gate, just be aware)

The LoL projection model runs a NEUTRAL kill environment by default — no
series-moneyline source is wired into Feed-1 scan yet, so `series_p` is always
`None` and the model cannot differentiate favorite from underdog on its own. This
is expected behavior, not a bug; the skill's `### LoL` reasoning notes lean on
self-sourced matchup/favorite context to cover the gap until a series-price feed
lands. No action needed here beyond knowing why an early LoL pick's model
projection may look favorite-blind.
