# The Edge — MLB Accuracy Loop

Reasoning-first MLB player-prop prediction system. Python assembles **verified
data + projections**; **The Edge v3.0** (`the-edge-SKILL-v3.0.md`) reasons over
compact packets with the line withheld; a zero-token Python job **auto-grades**
every pick into Supabase so the model can be **calibrated against reality**.

**Supabase is the single source of truth** (tables `picks` and `bets`; schema in
`migrations/0001_pickstore.sql`). Airtable is retired — `edge/airtable.py` is only a
compatibility shim over the Supabase store. The old Excel tracker is retired to
`archive/` — do not log picks there.

---

## Setup (once)

1. `python -m pip install -r requirements.txt`
2. Get the Supabase project URL and service-role key from the Supabase project
   settings (this repo is public — keep both out of committed files).
3. Set `SUPABASE_URL=...` and `SUPABASE_KEY=...` in a git-ignored `.env` at the repo
   root (`scripts/log_picks.py` auto-loads it) and export the same names in the shell
   for the other CLIs (e.g. `edge.grade_run_cli`).

### ⚠️ TLS / certificate setup (read this if live calls fail)

If a live call fails with
`SSLError ... CERTIFICATE_VERIFY_FAILED ... unable to get local issuer certificate`,
your machine/network is behind a **TLS-intercepting proxy** (corporate security
appliance, e.g. Zscaler). Python doesn't trust the proxy's root CA by default.
This is a **config** issue, not a code bug — every HTTPS call (MLB, ESPN,
Supabase) is affected. Fix it by pointing Python at a CA bundle that includes
your proxy's root certificate:

- bash: `export REQUESTS_CA_BUNDLE=/path/to/corp-root-ca.pem`
- PowerShell: `setx REQUESTS_CA_BUNDLE "C:\path\to\corp-root-ca.pem"`

`requests` honors `REQUESTS_CA_BUNDLE` automatically — no code change needed.
Export your proxy's root CA from the OS trust store, or run the pipeline from a
network without TLS interception.

---

## Daily flow

1. **Scan (auto-source + project + enrich)** — `python -m edge.scan` pulls tonight's
   MLB props from **PrizePicks** (standard lines) and **Underdog**, merges them
   (keeping cross-book line differences), fetches verified stats from MLB
   StatsAPI, projects the props it models numerically (Strikeouts, Hits, Total
   Bases), pre-ranks, and writes two files:
   - **`board.json`** — the full deduped board, every prop annotated with the model's
     projection + lean, the inputs that fed it, recent-form-vs-line, and home/away
     splits (or a `skip_reason` when un-rated). This is what the dashboard reads.
   - **`focus_set.json`** — the in-focus subset in the v3.0 skill's shape, line withheld.

   Add `--publish` to upload `board.json` to Vercel Blob for the dashboard (needs
   `BLOB_READ_WRITE_TOKEN`): `python -m edge.scan --publish`.
   Boards that fail are skipped loudly, never silently.
   - Manual entry still works for one-offs / Sleeper via `edge.intake.parse_props_input`.
   - Other prop types are sourced + gradeable but not yet auto-projected (no projector).
2. **Dashboard** — `dashboard/` (Next.js). `cd dashboard && npm run dev` to view tonight's
   board, ratings, and the inputs behind them, and to export the blind focus list for the
   v3.0 skill. Deploys to Vercel; reads `board.json` from Blob (falls back to a fixture).
3. **Reason** — hand the focus-set packets to **The Edge v3.0**
   (`the-edge-SKILL-v3.0.md`) in a Claude session. It blind-projects, reasons
   MLB-native, refutes itself, and emits pick-log-ready fields.
4. **Log** — picks → the Supabase `picks` table as `Pending`
   (`python scripts/log_picks.py`; schema in `migrations/0001_pickstore.sql`).
5. **Grade (next day)** — `python -m edge.grade_run_cli` pulls box scores and
   writes Win/Loss/Push + the actual value back to Supabase.
6. **Calibrate** — every ~25 graded picks: fetch graded rows, map them with
   `edge.calibrate.picks_from_rows`, run `edge.calibrate.calibrate`, and read
   `format_report` — accuracy by edge type / prop type / confidence vs. the naive
   baseline. Suppress conclusions below 50 decided picks.

   For the **baseline benchmark** to populate, store the model's blind baseline
   lean at pick time in the `baseline_lean` column (the assembler computes
   it onto `packet.meta.baseline_lean`; have the v3.0 skill emit it). Until that
   field exists, hit-rate/edge-type/calibration still work; only the
   model-vs-baseline column stays empty.

## Graduation bar (paper → real money)

≥ 50 graded BET-grade picks, hit rate ≥ ~57%, beating the season-average
baseline, confidence calibrated within ±7%, and positive CLV. See
`docs/superpowers/specs/2026-06-21-the-edge-mlb-accuracy-design.md`.

## Tests

`python -m pytest -q`  — all logic is unit-tested offline (no network needed).
