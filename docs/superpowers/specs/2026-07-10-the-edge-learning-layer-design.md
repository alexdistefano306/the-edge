# The Edge — Learning Layer (ML Calibration + Skill Feedback Loop) — Design

*2026-07-10 · green-lit in-session · driven by the first backtest verdict (docs/backtests/2026-07-10-model-backtest.md): UNDER leans 63.1% vs OVER 50.1%; every P(over) bucket ≥0.55 lands at 48–54% actual (≥0.70 bucket: 47.5%); Hits 56.1% / TB 48.3% / Ks 52.7%.*

## Goal

Two coupled halves of one loop, per the user's directive ("create a machine-learning basis… make sure every data-based piece of information is used… and add the data layer so the skill too can improve over time"):

- **A. Model learning layer** — a versioned training dataset built from everything the system stores, a *learned calibration* that corrects the measured miscalibration (over-bias, winner's-curse tail, per-prop differences), and a champion/challenger gate so model changes ship only when the backtest says they're better.
- **B. Skill feedback loop** — structured decision-data the skill logs (beyond v3.2's provenance), plus a nightly **scorecard** injected into every skill run so the skill reads its own track record before reasoning. The skill stops starting from zero each night.

## A. Model learning layer

### A1. Feature capture (fix the gap going forward)

The slim line snapshots carry `prob_over`/`lean`/`line` for all props but full model inputs (`mu`, `platoon_mult`, `expected_pa`, `park_factor`, `opp_*_factor`) only for focus props. **Extend `scripts/publish-blob.mjs`** so every **projectable** prop's snapshot entry carries `mu` and the numeric `inputs` fields (~260 props × a few floats; snapshot stays well under 100KB). Historical rows lack these — accepted; the dataset carries nullable feature columns and the calibrator uses what exists per era.

### A2. Dataset builder — the "strong data-storing layer"

`edge/dataset.py` (pure) + `edge/dataset_run_cli.py` + `dataset.yml` (manual + weekly cron):
- Reuses the backtest machinery (`closing_by_date`, `parse_boxscore_stats`, `list_snapshot_paths`) to join every archived closing row to its boxscore label.
- Emits one row per graded prop per slate: `date, player_key, prop_type, book, line, prob_over, lean, mu, platoon_mult, expected_pa, park_factor, opp_factor, actual_value, outcome(over/under/push)` — nullable where history predates capture.
- Output: **SQLite** (`training.sqlite`, stdlib, house-consistent), published to Blob at `ml/training.sqlite` + a row-count/date-range manifest printed in CI. Not committed to the repo (grows unboundedly); the Blob copy is the canonical store, rebuilt idempotently from archives on every run (archives remain the source of truth).

### A3. Calibrator — the fix for the measured problems

`edge/calibrator.py` (pure, **dependency-free**: logistic regression via plain-Python gradient descent, fixed seed/epochs, fully unit-testable):
- Features v1: `logit(prob_over)`, prop-type one-hots (Strikeouts/Hits/Total Bases), lean-direction indicator. Label: outcome==over (pushes excluded). This shape directly corrects: global over-bias (intercept + direction term), per-prop miscalibration (TB gets crushed toward 0.5, Hits keeps its signal), and tail overconfidence (slope < 1 on the logit).
- Trains on `training.sqlite` minus a **held-out block of the most recent 3 slates**; outputs `calibration.json` (coefficients + training metadata + holdout metrics).
- **Champion/challenger gate in the training CLI:** challenger ships only if holdout log-loss beats raw `prob_over` AND the identity champion (current calibration.json, if any). Otherwise the CLI prints the loss table and exits without publishing — loudly, per house honesty rules.
- `calibration.json` publishes to Blob (`ml/calibration.json`); **the scan applies it at board build**: each projection gains `cal_p` (calibrated P(over)) alongside raw `prob_over`; focus **ranking switches to cal_p-based edge** (the existing 0.30–0.70 clamp stays as a backstop); displayed values show both. Missing/unfetchable calibration.json → scan proceeds uncalibrated (fail-soft, `cal_p = null`).
- The Model Version bump to v3.3 happens once, in the skill update (B3), covering both the calibration arrival and the new logging fields — one cohort boundary, not two.
- GBM on the full feature set: **parking lot** until calibration's ceiling is measured (rerun backtest on cal_p after ~2 weeks).

## B. Skill feedback loop

### B1. Structured decision-data (skill logs more of its process)

Three new Picks fields (programmatic provisioning, same Metadata-API pattern):
| Field | Type | Content |
|---|---|---|
| `Reveal Delta` | number, precision 2 | revealed line − Blind Projection (how far the market was from the skill's blind read) |
| `Model Agreement` | singleSelect: `agrees` / `disagrees` / `no_model` | skill's final direction vs the packet's model lean at pick time |
| `Data Gaps Hit` | singleLineText | comma-joined gap tags the skill actually encountered (from the packet's data_gaps + its own research misses) |

These make the skill's *process* sliceable: does it win when it disagrees with the model? do large reveal deltas predict misses? which data gaps correlate with losses?

### B2. The scorecard — the skill reads its own record every run

- `edge/scorecard.py` (pure) + a step **riding `clv.yml`** (which already holds the Airtable key nightly): compute from graded picks — reliability by confidence decade, hit rate + avg CLV by Edge Type / Key Factor / prop type / Model Agreement, sample sizes, and two generated lines: "working: …" / "not working: …" (top/bottom tags by CLV, min n=5). Publish `skill/scorecard.json` to Blob.
- **Dashboard export carries it:** `buildExport` prepends a `scorecard` block (fetched server-side with the board) so every packet the skill ingests opens with its own track record. Zero extra usage cost — it's part of the same paste.
- Small-sample honesty: every scorecard line carries `n`; below the existing graduation thresholds the scorecard says "insufficient sample — priors unchanged" rather than tiny-n noise.

### B3. Skill v3.3

The skill md gains: the three new logging fields (with field IDs, REQUIRED on every pick); a **Step 0.5 — "Read your scorecard"** instruction (adjust priors by what's working/not working; cite the scorecard when it changes a call; never let it override the blind read of tonight's data — it tunes priors, not conclusions); `cal_p` documented in the packet field-notes (calibrated model probability — the reference anchor; raw prob_over retained); Model Version = v3.3; changelog. Bundle rebuilt (Python zipfile); **user uploads** (manual, as always).

## Sequencing (one plan, 3 PRs)

PR-1 `feat/learning-dataset`: A1 snapshot enrichment + A2 dataset builder + `dataset.yml`, first CI run publishes `ml/training.sqlite`.
PR-2 `feat/learning-calibrator`: A3 calibrator + gate + `calibrate-model.yml` (manual+weekly) + scan applies `cal_p` + ranking switch, first CI run publishes or loudly declines.
PR-3 `feat/skill-feedback`: B1 fields + B2 scorecard (clv.yml rider + Blob + export prepend) + B3 skill v3.3 bundle.
Then: rerun `backtest.yml` scoring `cal_p` where present (the champion/challenger receipt), deploy dashboard, user uploads v3.3.

## Error handling & honesty

Every new artifact fetch is fail-soft (missing calibration/scorecard → feature absent, never a crash). The calibrator NEVER ships a model that loses to raw on holdout. The scorecard never asserts below min-n. Dataset rebuilds are idempotent from archives. All CI artifacts print their manifests (rows, date ranges, losses) into run logs.

## Out of scope

GBM / full-feature model (post-calibration ceiling). Auto-revision of the skill file (manual review ritual remains the governor). NBA features. Kelly re-enable on cal_p (needs live validation first). Retro-backfilling features that were never captured.
