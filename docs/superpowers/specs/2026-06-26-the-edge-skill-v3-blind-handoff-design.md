# The Edge — Focus→Skill Handoff & v3.0 Blind Workflow — Design

## Purpose

Make the end-to-end workflow runnable for the first time by reconciling the `/the-edge`
reasoning skill to consume the dashboard's existing **blind (line-withheld) focus export**,
standardizing the skill on one canonical version (**v3.0**), recording **BET status**
explicitly, and documenting a **daily runbook**. This unblocks the owner from starting to
run the focus → skill → picks → builder → ledger → settle loop in evaluation mode (no real
money yet — paper tracking to build the sample).

## Background / current state

- The dashboard "Export focus" button (`dashboard/components/ExportButton.tsx` →
  `buildExport` in `dashboard/lib/exportList.ts`) already copies the ~15 focus props to the
  clipboard as **pretty-printed JSON, line withheld by default**:
  `{player, team, opponent, prop_type, projection, recent_form, splits, inputs, data_gaps}`.
  The "include lines" checkbox is an explicit opt-in. This is the blind / v3.0 shape and is
  already correct — **no app change needed for the export.**
- The committed skill `the-edge-SKILL-v2.1.md` expects manual `Player | Stat | Line | Book`
  text input (with the line). It cannot parse the JSON export, and seeing the line breaks
  blind reasoning.
- **Version drift:** the skill body labels itself v2.0/v2.1 inconsistently; `edge/scan.py`
  (`_to_reasoning_packet`) and `exportList.ts` already reference a **"v3.0"** skill that
  doesn't exist on disk.
- The Airtable **Picks** table has no "Bet Status" field; BET/NO-BET is only derivable today.

## Decisions (locked)

- **Canonical version: v3.0.** Create `the-edge-SKILL-v3.0.md`; delete `the-edge-SKILL-v2.0.md`
  and `the-edge-SKILL-v2.1.md`.
- **Add a real `Bet Status` field** (singleSelect: `STRONG BET` / `BET` / `NO BET`) to the
  Picks table; the skill logs it directly. Rationale: the Builder should only build from BET
  picks, and calibration measures accuracy *on bets* — storing it beats re-deriving it.

## Scope — what changes

### 1. Skill v3.0 — new `the-edge-SKILL-v3.0.md` (supersedes v2.1)

Carry over all of v2.1, with these edits (from the skill-auditor proposal, line refs into
the v2.1 file):

- **Workflow 1 input (replaces ~lines 605-622):** accept the pasted **blind JSON array** from
  the dashboard export (shape above; `line` absent by design). Drop the `Player|Stat|Line|Book`
  quick-entry and `parse_props_input()`. `projection.{mu,prob_over,lean}` is a reference
  anchor/prior for Step 1's numerical sanity check — never the verdict. Pre-pulled
  `recent_form/splits/inputs` *supplement* but do not replace the mandatory Tier-1 data pull;
  `data_gaps` carry into the pick card's DATA GAPS line. If a `line` key is present (user
  opted into "include lines"), ignore it during Steps 1-5 and treat it as the reveal in Step 6.
- **Steps 1-5 run blind** (no line). Step 5 (Read the Market Signal) captures market
  *direction* (movement, sharp vs. public, reverse line movement) **qualitatively**, not the
  line value (one inserted sentence at the Step 5 escape-hatch).
- **New "Line Reveal" step (between Steps 5 and 6):** resolve the line in order —
  (1) skill-sourced from the odds search done during the data pull; (2) else ask the user
  once to paste `Player | Prop | Line | Book`. The Step-1 projection is **frozen** before
  reveal — only OVER/UNDER, BET status, and confidence-relative-to-line are decided after.
- **Step 6 reveal-and-compare (insert at the Step 6 head):** place the reasoning-derived
  range beside the revealed line → range above line = OVER, below = UNDER; distance from the
  line = the edge signal; the export's `lean` is corroboration, not the decision. The rest of
  Step 6 (confidence guide, Bet Status thresholds, edge type, risk flags) is **unchanged**.
- **Logging:** unchanged Airtable Picks logging, plus log the new **Bet Status** field. All
  six Builder-needed fields (player, team, prop_type, line, direction, confidence) remain
  captured; `line` is filled from the revealed value. Keep a documented fallback contract
  (BET = Confidence ≥ 60 + a non-Statistical edge) so downstream is robust if a row lacks
  Bet Status.
- **Version stamps:** set every version marker (front-matter, body banner, section tags,
  tracking-block stamp, `Model Version` Airtable constant, footer) to **v3.0**; add a v3.0
  VERSION HISTORY entry documenting the blind JSON input + reason-blind-then-reveal verdict.
  New picks log `Model Version = v3.0`; existing rows are never retroactively changed.

### 2. Airtable — add `Bet Status` field

Add a singleSelect `Bet Status` (`STRONG BET` / `BET` / `NO BET`) to the Picks table
(base `appZnLemex9T5mqfj`, table `tblOW46BXyD7XyNlF`) via the Airtable MCP. Additive;
existing records unaffected (blank).

### 3. Install / sync v3.0 as the live `/the-edge`

The repo markdown is the **source of truth**; `/the-edge` runs an **installed** skill
(`anthropic-skills:the-edge`). Editing the repo file does not automatically update the live
skill. Confirm and document how the v3.0 markdown becomes the live skill (copy / symlink /
package — exact mechanism to be verified during planning, e.g. the `the-edge.skill` bundle).
**Without this step the dashboard exports v3.0 input but `/the-edge` still runs old reasoning.**

### 4. Daily runbook (`docs/the-edge-runbook.md`)

The exact nightly procedure: scan runs automatically (or `python -m edge.scan --publish`) →
open the dashboard → **Export focus** (lines withheld) → in Claude, `/the-edge` + Ctrl+V →
skill reasons blind → reveal lines → picks auto-log to Airtable Picks (with Bet Status) →
open the **Builder** tab → assemble a slip → **Send to Ledger** → auto-settle overnight →
review. Includes the "what to check" at each step.

## Out of scope (separate builds)

- **Bankroll / staking** sizing — slots into the Builder/Ledger; its own build.
- **Calibration / validation** surface — sub-project A in the broader program.
- The two **learning loops** (skill + focus).
- `focus_set.json` — `scan.py`'s separate `reasoning_view/meta` artifact diverges from the
  flatter clipboard export; the **clipboard export is the live path**, so `focus_set.json` is
  secondary and left as-is (note the divergence; don't wire it).
- **Dashboard redesign.**

## Risks / notes

- The Step 6 verdict edit is the highest-touch change (core reasoning); everything else is
  low-risk wording/version work.
- The skill is a **prompt, not code** — "testing" means running it on a real focus export and
  inspecting the pick cards + Airtable logging. The runbook doubles as the manual test.
- The install/sync mechanism (§3) is the one unknown; it must be nailed in planning or the
  change won't reach the live `/the-edge`.

## Testing / acceptance

- **Manual acceptance:** run v3.0 on a real dashboard focus export (or a representative
  sample). Verify it (a) parses the JSON, (b) reasons blind through Step 5, (c) reveals the
  line, (d) outputs valid pick cards, (e) logs to Picks with `Bet Status` + `Model Version=v3.0`.
  Then confirm the **Builder** reads those picks (`GET /api/picks`) and can assemble a slip.
- The app export path already has `dashboard/__tests__/exportList.test.ts`; no new app tests
  are required for this build.
