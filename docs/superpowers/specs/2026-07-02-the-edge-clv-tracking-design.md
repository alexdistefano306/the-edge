# The Edge — Closing-Line-Value (CLV) Tracking — Design

*2026-07-02 · brainstormed and approved in-session · sub-project 1 of 3 (CLV → sharper scan inputs → dashboard redesign)*

## Goal

Score every logged pick against the line it **closed** at, automatically, every night — so the system produces a per-pick edge signal within hours of the first real run, instead of waiting ~50 settled slips for win/loss calibration. Consistently beating the closing line is the standard leading indicator of real predictive edge; it also directly tests the skill's *selectivity* (do BET picks beat the close more than NO-BET picks?).

## Definitions

- **Closing line:** the line in the **last archived snapshot that still contains the prop**. The scan workflow already archives `lines/<timestamp>.json` to Vercel Blob every 30 minutes through the game-start window, and DFS apps pull a prop when its game locks — so last-seen ≈ close, within the 30-minute cadence.
- **CLV (line units), signed so positive = market moved toward the pick:**
  - Direction OVER: `CLV = closing_line − pick_line`
  - Direction UNDER: `CLV = pick_line − closing_line`
  - `CLV = 0.0` (line never moved) is real data, distinct from blank (couldn't compute).

## Architecture (approved: Option A — dedicated overnight job, write-back to Airtable)

```
lines/*.json (Vercel Blob, exists today)          Airtable Picks (exists today)
        │                                                  │
        └────────────► edge/clv.py (pure logic) ◄──────────┘
                            │  via edge/clv_run_cli.py (real fetchers)
                            │  run by .github/workflows/clv.yml (~4am ET + manual)
                            ▼
              PATCH Picks rows: Closing Line · CLV · Closing Captured At
                            │
                            ▼
        dashboard /api/clv?days=N  →  lib/clv.ts summary  →  CLV tab
```

Mirrors the existing settle pattern exactly: pure module + injected fetchers for offline tests, thin CLI for network, small scheduled workflow, loud failures, idempotent re-runs.

## Components

### 1. Airtable schema (one-time, programmatic — no manual clicking)

Three new fields on the Picks table (`tblOW46BXyD7XyNlF`, base `appZnLemex9T5mqfj`):

| Field | Type | Notes |
|---|---|---|
| `Closing Line` | Number, precision 1 | e.g. 7.0 |
| `CLV` | Number, precision 1 | signed; positive = beat the close |
| `Closing Captured At` | Single line text | ISO timestamp of the last-seen snapshot, for staleness checks |

Created via Airtable's Metadata API (`POST /v0/meta/bases/{base}/tables/{table}/fields`) using the existing `AIRTABLE_API_KEY`, as a one-time setup script in the implementation plan. Fallback if the key lacks `schema.bases:write` scope: create via the connected Airtable MCP during execution. Either way the user does nothing manually.

### 2. `edge/clv.py` (pure, no network)

- `closing_lines(snapshots) -> dict[key, {line, captured_at}]` — snapshots are parsed `lines/*.json` dicts in chronological order; key is `player.lower().strip() + "|" + prop_type.lower().strip()` (the same join convention as the dashboard's `pickKey` — line and book are NOT join keys). Later snapshots overwrite earlier ones, so the map ends holding each prop's last appearance.
- `clv_for_pick(pick, closing) -> {closing_line, clv, captured_at} | None` — applies the direction-signed formula; `None` when the pick's key is absent or the pick has no logged line (`line <= 0`).
- `score_pending(picks, snapshots) -> list[(record_id, fields_patch)]` — orchestration: which rows to PATCH.

### 3. `edge/clv_run_cli.py` (network, run by CI)

1. Compute the target slate dates: the last 3 ET calendar days (self-heals a missed night; ET via `zoneinfo`, consistent with `dates.ts` / scan).
2. List Blob snapshots: `GET https://blob.vercel-storage.com?prefix=lines/` with `Authorization: Bearer $BLOB_READ_WRITE_TOKEN` (same secret the scan workflow already has). A snapshot belongs to slate date = the ET calendar date of its `captured_at` (scans only run noon–11:30 pm ET, so capture-ET-date == slate date).
3. Download the matching snapshots (public URLs from the listing).
4. Read candidate picks from Airtable: `filterByFormula` = Game Date within the 3-day window AND `CLV` empty AND `Line > 0`, with pagination.
5. PATCH each computable row with the three fields. **Fill-empty-only:** the job never overwrites a non-empty CLV, so re-runs are idempotent and can't corrupt data.
6. Print a summary line (`Scored: N · No closing line yet: M · Skipped (no line): K`) and exit non-zero on any unexpected error (loud red ✗ in Actions; nothing partial is a problem because writes are per-row and fill-empty-only).

### 4. `.github/workflows/clv.yml`

- Schedule: `0 8 * * *` UTC (~4 am ET — after the last games lock and after the final scan snapshot) + `workflow_dispatch`.
- Secrets: `AIRTABLE_API_KEY`, `BLOB_READ_WRITE_TOKEN` (both already exist in the repo).
- Shape copied from `settle.yml` (checkout → Python 3.12 → pip install → run CLI). Own workflow (not folded into settle) so a CLV failure can't block slip settlement and vice versa.

### 5. Dashboard

- **`/api/clv?days=N`** (default 14, clamp 1–60): reads Picks rows for the window from Airtable (pagination + `filterByFormula` on Game Date, same helpers/pattern as `listTodaysPicks`), maps the three new fields onto an extended `SkillPick`, returns `{ picks, summary }`. Sits behind the existing site-wide Basic Auth middleware automatically. Degrades like `/api/picks`: on Airtable error returns `{ picks: [], summary: null, error }` with status 200 so the tab renders a message instead of breaking.
- **`lib/clv.ts`** (pure, Vitest-covered, like `summarizeLedger`): `summarizeClv(picks)` → `{ scored, avgClv, beat, matched, behind, byBetStatus: { BET-ish vs NO BET: { scored, avgClv, beatRate } }, byPropType }`. "BET-ish" groups STRONG BET + BET; comparison row needs both groups ≥ 1 scored pick to render.
- **CLV tab** (new entry in `ViewToggle`, deliberately compact — redesign is sub-project 3):
  - Three tiles: **Avg CLV**, **Beat rate** (`beat% · matched% · behind%`), **Picks scored**.
  - **Selectivity row:** `BET picks: avg CLV +x.x · NO-BET picks: avg CLV −y.y` — the direct test that the skill's BET/NO-BET discrimination is real.
  - Recent-picks table: date · player · prop · side · `pick line → closing line` · CLV (green positive / red negative / neutral zero) · Bet Status badge. Unscored picks show `—`.

## Error handling

| Case | Behavior |
|---|---|
| Pick's key never appears in any snapshot (name variant, prop untracked) | Fields stay blank; logged in the run summary; retried nightly within the 3-day window; never guessed |
| Pick has no logged line (`Line` 0/blank) | Skipped permanently (counted in summary) |
| Blob listing/download fails or snapshot JSON malformed | Job exits non-zero, touches nothing, retries next night |
| Line never moved | Writes `CLV = 0.0` (matched the close) — distinct from blank |
| Prop vanished early (e.g. pitcher scratched at 2 pm) | Closing Line still written from last appearance; `Closing Captured At` exposes the staleness so it's visible, not hidden |

## Known limitations (accepted)

- **Cross-book comparison:** the snapshot stores one line per player+prop (the merged board's primary book). A pick bet on Underdog may be scored against a PrizePicks-tracked line. DFS book lines differ little, and CLV is a leading indicator, not the ledger.
- **30-minute cadence:** the "close" can be up to ~30 minutes before actual lock; a late steam move can be missed.
- **Line-units CLV** isn't normalized across prop types (a 0.5 move on 1.5 Hits ≫ 0.5 on 6.5 Ks) — the by-prop-type breakdown in the summary is the mitigation; probability-based CLV is explicitly out of scope until calibration data exists.

## Testing

- **Python (pytest):** `closing_lines` last-seen semantics (prop present → absent → treated as closed at last appearance; later snapshot overwrites earlier); direction-signed CLV both sides; zero-move → 0.0; missing key / line ≤ 0 → skip; `score_pending` produces fill-empty-only patches. All offline via fixture snapshot dicts, mirroring `test_settle_run.py`.
- **TypeScript (Vitest):** `summarizeClv` tiles math, BET vs NO-BET split, empty/partial inputs; `/api/clv` days clamping; field mapping of the three new Airtable fields.
- **Manual acceptance (first real week):** after 2–3 nights of real picks, the CLV tab shows scored picks with sane closing lines spot-checked against the DFS app, and the Actions run prints its summary line green.

## Out of scope (later sub-projects / after data exists)

Sharper scan inputs (platoon splits, lineup-slot PA, bullpen, weather-in-projector) — sub-project 2. Dashboard redesign — sub-project 3. Probability-based CLV, odds-movement CLV for sportsbook lines, per-book snapshot archiving, alerting on negative-CLV streaks.
