# The Edge — Learning Loop (Structured Provenance + Automated Grading + Eval Tab) — Design

*2026-07-02 · brainstormed and approved in-session · follows the CLV build (spec 2026-07-02-the-edge-clv-tracking-design.md)*

## Goal

Make the system able to improve: record the full "why" behind every pick at pick time (tags that can be sliced + the complete reasoning that can be read + the skill's blind numeric projection), automate the pick grading that currently never runs, backfill what the model believed, and surface it all in an Eval tab with a review-due banner — so every ~25 decided picks the skill's logic gets revised from evidence and re-measured under a bumped Model Version.

**Principle (from the design discussion):** recording is maximal from day one (data not recorded at pick time is gone forever); analysis stays lean until sample size justifies more. Retro-analysis tooling over the reasoning blobs is deferred; the blobs themselves are not.

## Part 1 — Data model: six new Picks-table fields

Picks table `tblOW46BXyD7XyNlF`, base `appZnLemex9T5mqfj`. Provisioned idempotently via the Airtable Metadata API, same mechanism as the CLV fields (`edge/clv_fields.py` pattern).

**Written by the skill at pick time (v3.1 logging contract):**

| Field | Type | Content |
|---|---|---|
| `Edge Type` | singleSelect: `Structural` / `Situational` / `Statistical` / `Market` / `Other` | The one primary reason bucket. Required. |
| `Key Factors` | multipleSelects, fixed 12-choice vocabulary (below) | 2–4 tags. Required. Fixed vocabulary — no free text — so slices stay consistent. |
| `Reasoning` | multilineText | The full blind reasoning card, verbatim. Required. |
| `Blind Projection` | number (precision 2) | The skill's frozen Step-1 numeric estimate of the stat, recorded before the line reveal. Required. |

**Key Factors vocabulary (exactly these 12):** `platoon`, `park`, `weather`, `opp-pitcher`, `opp-lineup-k`, `recent-form`, `lineup-spot`, `rest-workload`, `bullpen`, `market-signal`, `injury-news`, `umpire`.

**Backfilled overnight by the CLV job (fill-empty-only, same write as the CLV patch):**

| Field | Type | Content |
|---|---|---|
| `Model P(over)` | number (precision 2) | `prob_over` from the pick's closing snapshot entry (snapshots already carry it). |
| `Baseline Lean` | singleSelect: `Over` / `Under` | The snapshot's `lean` — the dumb-model benchmark `edge/calibrate.py` already consumes. Snapshot lean `"lean"` (neutral) → field left blank. |

Convention: backfill uses the **closing** snapshot (the model's final view) — one consistent rule, zero extra downloads. Known nuance, accepted: `prob_over` is line-relative, so it reflects the closing line, not the line at pick time.

**Snapshot enrichment:** `scripts/publish-blob.mjs` adds, for **in-focus props only**, `mu` and the `inputs` factor dict to each snapshot entry. Keeps snapshots slim while banking the raw material for future predictor analysis (and enables a later `Model Mu` backfill without schema regret).

## Part 2 — Automation

1. **`.github/workflows/grade.yml` (the missing piece):** nightly pick grading via `python -m edge.grade_run_cli` — same schedule as settle (`0 4,6,13 * * *` UTC ≈ 12 am / 2 am / 9 am ET), `workflow_dispatch`, concurrency group `edge-grade`, secret `AIRTABLE_API_KEY`. Without this, Results stay Pending forever and no learning is possible.
2. **Backfill rides `clv.yml`:** `edge/clv.py` extends `closing_lines()` to also carry `prob_over`/`lean` per key, and `clv_for_pick()`'s patch gains `Model P(over)` + `Baseline Lean` (omitted when absent from the snapshot). Same sentinel (`Closing Captured At` blank), same idempotency, no new workflow.
3. **Skill v3.1:** the logging contract gains the four new fields (with their Airtable field IDs), the fixed Key Factors vocabulary, an instruction that all four are REQUIRED on every logged pick, and `Model Version = "v3.1"`. Ordering enforced by the plan: provision fields → read their field IDs → update `the-edge-SKILL-v3.0.md` (filename stays; only the internal version fields bump — same convention as v3.0.1) → rebuild `the-edge.skill` (Python zipfile, per PR #18's lesson) → **user uploads via Claude Desktop and confirms the v3.1 banner** (the one manual step).

## Part 3 — Eval tab + review ritual

**`GET /api/eval`** — fetches ALL picks via a new `listAllPicks()` (offset pagination, no filter — the table is small; ~15 picks/night) and returns `{ picks, summary }` where `summary = summarizeEval(picks)` from a new pure `dashboard/lib/eval.ts`. Degrades like `/api/picks`/`/api/clv` (200 + error string). Behind the existing Basic Auth.

**`summarizeEval(picks)` computes:**
- **Calibration:** decided count, hit rate, hit rate by confidence decade (60s/70s/80s) with sample sizes — the TS twin of `edge/calibrate.py`'s reliability curve.
- **Reasons that work:** hit rate + avg CLV + sample size by `Edge Type`, by each `Key Factors` tag, and by prop type.
- **Skill vs model vs baseline:** agreement rate between skill Direction and model lean (from `Model P(over)` ≥/< 0.5); on disagreements, who was right; baseline-correct rate (existing calibrate semantics); blind-projection accuracy = mean absolute error of `Blind Projection` vs `Actual Value` (decided picks with both present).
- **Logging completeness:** % of v3.1+ picks with the skill-written fields present, plus per-field missing counts — so silent logging drift is visible immediately (the design's flagged top risk). Measured over the three fields mapped into the API (`Edge Type`, `Key Factors`, `Blind Projection`); `Reasoning` blobs deliberately stay out of the dashboard payload, and their completeness is auditable in Airtable directly.
- **Review banner:** `REVIEW_SAMPLE = 25`. Current version = `Model Version` of the most recent pick; when decided picks under that version ≥ 25 → `reviewDue: true` with the count. Under 25 decided (any version), every section shows a "small sample — no conclusions" caveat, mirroring `calibrate.py`'s `below_threshold`.

**Eval tab** (new `ViewToggle` entry beside CLV, compact like the CLV panel): completeness + calibration tiles up top, review-due banner when firing, then the three breakdown sections. Every number displays its sample size.

**The ritual (runbook addition):** when the banner fires — bring the Eval tab to a session with Claude; read the worst cohorts' `Reasoning` cards; decide specific skill changes; ship them; bump `Model Version` (v3.1 → v3.2), which resets the counter and keeps cohorts comparable so the change itself gets re-measured. Record → grade → slice → read → revise → re-measure.

## Error handling

| Case | Behavior |
|---|---|
| Skill omits a required field | Pick still logs (never block logging); Eval's completeness % and per-field counts expose it |
| Snapshot entry lacks `prob_over`/`lean` | Backfill omits those keys; CLV fields still write; retried rows only while `Closing Captured At` is blank (i.e., not retried after CLV writes — accepted: same-night snapshots don't change) |
| Grading can't find the box score / player | Existing `grade_run` behavior: row stays Pending, retried next run |
| `grade.yml` / `clv.yml` failure | Loud non-zero exit, nothing partial (per-row writes), nightly retry |
| Zero graded picks yet | Eval tab renders with "no decided picks yet" empty states, never errors |

## Testing

- **Python (pytest):** extended `closing_lines` carries prob_over/lean; extended `clv_for_pick` patch includes/omits backfill keys correctly; field provisioning list grows by the new field specs (idempotent as before).
- **TypeScript (Vitest):** `summarizeEval` — calibration buckets, per-tag/per-edge-type slices (multi-select parsing), disagreement accounting, MAE, completeness %, review-banner threshold at exactly 25, small-sample caveat; `listAllPicks` pagination; field mapping for the six new fields (multi-select array → string[]).
- **Manual acceptance:** after 2–3 real nights — picks show Result + Actual Value without manual grading; new picks carry all four skill fields (completeness 100%); backfilled model fields present; Eval tab renders with small-sample caveats.

## Out of scope

Retro-analysis tooling over `Reasoning` blobs (deferred until ~100 picks; the blobs are recorded from day one so nothing is lost). Automatic tuning of model constants. `Model Mu` backfill (enabled by the snapshot enrichment; add when the ritual wants it). Sharper scan inputs (sub-project 2) and dashboard redesign (sub-project 3) remain queued behind this.
