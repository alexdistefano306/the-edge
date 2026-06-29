# The Edge — Focus→Skill Handoff & v3.0 Blind Workflow — Design

## Purpose

Make the end-to-end workflow **actually runnable for the first time** by (A1) hardening the
dashboard's Picks↔board handoff so the skill's logged picks reach the Builder, and (A2)
reconciling the `/the-edge` skill to consume the dashboard's existing blind (line-withheld)
focus export. Unblocks the owner from running scan → skill → picks → Builder → Ledger →
settle daily, tracking **slip-level ROI** (paper = real; consistent paper wins precede real
money). Verified by a pre-build review panel (Product / pre-mortem / install) — see "Review
findings folded in."

## Background / current state

- The dashboard "Export focus" button (`ExportButton.tsx` → `buildExport` in `exportList.ts`)
  already copies ~15 focus props to the clipboard as **pretty JSON, line withheld by default**.
  Correct as-is.
- The committed `the-edge-SKILL-v2.1.md` expects manual `Player | Stat | Line | Book` text and
  needs the line — it can't consume the blind JSON.
- **The live `/the-edge` is an uploaded Claude Desktop skill, NOT a repo file.** It lives at
  `…\AppData\Roaming\Claude\local-agent-mode-sessions\skills-plugin\…\skills\the-edge\SKILL.md`
  (plugin `anthropic-skills`), is currently **v2.0**, and is byte-identical to the repo's
  `the-edge.skill` ZIP bundle. Editing/committing the repo `.md` changes nothing at runtime.
  A stub `the-edge-SKILL-v3.0.md` (short MLB draft) already exists and must be reconciled.
- The slip-builder code (built earlier) has **latent join bugs** that never surfaced because no
  real skill data ever flowed through it (see A1).

## Decisions (locked)

- **Canonical skill version: v3.0.** Author the blind-workflow v3.0; delete `v2.0.md` + `v2.1.md`.
- **Add a real `Bet Status` field** (singleSelect `STRONG BET` / `BET` / `NO BET`) to the Picks
  table, **and plumb it through to the Builder** (the field alone is inert otherwise).
- **Staking = fractional Kelly**, default **0.25** (0.5 option), shown as a *suggested* stake
  from a bankroll input + the slip's win-prob × multiplier; user can override. Full
  bankroll-balance tracking is deferred.
- **No paper/real tag.** Paper and real are one track record; the Ledger's per-slip ROI is the
  evaluation metric (leg hit-rate is explicitly not — losing parlays at 80%/leg is the failure
  mode being guarded against).

---

## A1 — Dashboard handoff hardening (code, TDD)

Fixes that make the skill's picks actually reach the Builder, plus Kelly staking. All in
`dashboard/`; unit-testable.

1. **Timezone — compute "today" in ET, not UTC.** `app/api/picks/route.ts` uses
   `new Date().toISOString().slice(0,10)` (UTC) — after ~8pm ET that's already tomorrow, so
   evening picks filter to the wrong day. Compute the date in `America/New_York`.
   *(Note: the date FORMAT is fine — Airtable returns date fields as ISO `YYYY-MM-DD` on read,
   verified against live Picks rows; only the timezone is wrong.)*
2. **Join on `player | prop_type` (drop the line).** `slipBuilder.ts:pickKey` includes the
   line, but in the blind flow the skill's revealed line is independently sourced and can
   differ from the board line → silent "no pick." Join on normalized `player | prop_type`
   (a player rarely has two same-type props on one slate); keep date scoping via the route's
   today-filter.
3. **Plumb `bet_status` end to end.** Add `bet_status` to `SkillPick` + `fieldsToPick` +
   the `/api/picks` read; surface it on the `BuilderLeg` overlay so the Builder can mark/filter
   **BET / STRONG BET** legs (NO-BET picks are logged for calibration but shouldn't be built into
   slips).
4. **Surface route errors.** `/api/picks` swallows errors into `{picks:[]}`; the Builder shows an
   empty list either way. Render the route's `error` (already returned in the body) in the
   Builder so a date/env/join failure is diagnosable on the first run instead of looking "empty."
5. **Kelly suggested stake.** Add `kellyStake(winProb, multiplier, bankroll, fraction)` to
   `slipBuilder.ts` (`f* = winProb − (1−winProb)/(multiplier−1)`, stake =
   `bankroll · fraction · max(0, f*)`, fraction default 0.25). Add a **bankroll** input + a
   **Kelly fraction** select (0.25 / 0.5) to the Builder; show the suggested stake; prefill the
   slip stake with it (user-overridable). Labeled "suggested — only as good as the win-prob."

**A1 tests:** ET-date computation; line-agnostic join (a pick with a different line still
matches); `bet_status` mapping; `kellyStake` math (incl. negative-edge → 0). `tsc` + full
Vitest green.

---

## A2 — Skill v3.0, bundle, runbook, install (authoring / ops)

### Skill v3.0 (`the-edge-SKILL-v3.0.md`, supersedes v2.0/v2.1; reconcile the existing stub)
Carry over all of v2.1, with the blind-workflow edits (from the skill-auditor proposal):
- **Workflow 1 input** → accept the pasted **blind JSON array** from `buildExport`
  (`player, team, opponent, prop_type, projection, recent_form, splits, inputs, data_gaps`;
  `line` absent by design). Drop the `Player|Stat|Line|Book` quick-entry + `parse_props_input()`.
  `projection.{mu,prob_over,lean}` is a Step-1 sanity-check anchor/prior, never the verdict.
- **Steps 1–5 run blind**; Step 5 captures market *direction* qualitatively, not the line value.
- **New "Line Reveal" step (5→6):** line resolves from the skill's odds search, else the skill
  asks the owner once to paste lines. Projection is frozen before reveal.
- **Step 6 reveal-and-compare:** range vs. revealed line → OVER/UNDER; distance = edge; the
  export's `lean` corroborates, doesn't decide. Rest of Step 6 unchanged.
- **Logging contract (must match A1):** log `prop_type` **verbatim from the export string**
  (board uses exactly `Strikeouts` / `Hits` / `Total Bases` — no synonyms/abbreviations); log
  the revealed `line`, `direction`, `confidence`, `team`, `Game Date` (ET), and the new
  **`Bet Status`**; set `Model Version = v3.0`. Keep a fallback note (BET = Confidence ≥60 + a
  non-Statistical edge) for robustness.
- **Version stamps** → all v3.0; add a v3.0 VERSION HISTORY entry.

### Bundle + install (operational — owner action)
The live skill is an uploaded artifact, so making v3.0 live is **not** a git change:
1. Convert the v3.0 markdown to the installable convention (`name: the-edge` + single
   `description:` frontmatter) and **rebuild `the-edge.skill`** (a ZIP whose single entry is
   `the-edge/SKILL.md`).
2. **Owner uploads `the-edge.skill` through Claude Desktop's skill UI** (the same flow that
   produced the current v2.0). Exact UI action confirmed at execution; verify post-upload that
   `…\skills\the-edge\SKILL.md` shows the v3.0 banner and logs `Model Version=v3.0`.

### Runbook (`docs/the-edge-runbook.md`)
- **One-time first-run pre-flight:** v3.0 is the *installed* skill; `Bet Status` field exists;
  the three Airtable env vars are live in Vercel; the Bets table exists.
- **Daily loop:** scan (auto, or `python -m edge.scan --publish`) → dashboard → **Export focus**
  (lines withheld) → `/the-edge` + Ctrl+V → reason blind → **Line Reveal** (verbatim: which app's
  line is authoritative — the DFS platform you'll bet, not a sportsbook; the exact paste format;
  confirm rather than re-paste if the skill self-sourced it) → picks auto-log → **Builder** (BET
  legs, Kelly suggested stake) → **Send to Ledger** → overnight settle.
- **Settle confirmation:** where to see the `settle.yml` run / green check; manual W/P/L fallback
  for PrizePicks Flex partials.
- **No-BET / skip-day rule:** NO-BET picks still log (calibration) but build no slip; skipping a
  day is fine (the sample is per-pick, not per-day).

---

## Acceptance — prove the loop *closes* (not just "a slip can be assembled")

Follow **one** slip the whole way: paste a real focus export into v3.0 → it logs picks (with
`Bet Status`, `Model Version=v3.0`, ISO ET Game Date, verbatim prop_type) → `GET /api/picks`
returns them (correct ET day) → the Builder shows them as **matched BET legs** with confidence +
Kelly stake → **Send to Ledger** creates a **Pending** Bets row → the next **settle** run flips it
to Win/Loss/Partial with correct P/L. That round-trip is the real acceptance test.

## Out of scope (separate builds)

- Full bankroll-balance tracking; calibration/validation surface; the two learning loops;
  `focus_set.json` reconciliation (the clipboard export is the live path); dashboard redesign;
  CLV/closing-line capture (explicitly dropped from the graduation bar — profitability, not
  beating the close).

## Review findings folded in (pre-build panel)

- **Product:** flat-stake → (owner) fractional Kelly; loop-closes acceptance; line-reveal +
  settle runbook; no-BET/skip-day; first-run pre-flight. (Paper/real tag dropped per owner.)
- **Pre-mortem:** date *format* = false alarm (verified ISO); timezone, line-as-join-key,
  prop_type vocabulary, inert Bet Status, and silent failure = real → all in A1/A2.
- **Install:** live skill is an uploaded Claude Desktop artifact (v2.0); deploy = rebuild
  `.skill` + owner upload; deleting v2.0/v2.1 `.md` is safe.
