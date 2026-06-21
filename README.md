# The Edge — MLB Accuracy Loop

Reasoning-first MLB player-prop prediction system. Python assembles **verified
data + projections**; **The Edge v3.0** (`the-edge-SKILL-v3.0.md`) reasons over
compact packets with the line withheld; a zero-token Python job **auto-grades**
every pick into Airtable so the model can be **calibrated against reality**.

**Airtable is the single source of truth** (base `appZnLemex9T5mqfj`, table `Picks`).
The old Excel tracker is retired to `archive/` — do not log picks there.

---

## Setup (once)

1. `python -m pip install -r requirements.txt`
2. Create an Airtable Personal Access Token (scopes: `data.records:read`,
   `data.records:write`; with access to the Prediction Model base).
3. Set it:
   - PowerShell: `setx AIRTABLE_API_KEY "pat..."`  (reopen the shell after)
   - bash: `export AIRTABLE_API_KEY=pat...`

### ⚠️ TLS / certificate setup (read this if live calls fail)

If a live call fails with
`SSLError ... CERTIFICATE_VERIFY_FAILED ... unable to get local issuer certificate`,
your machine/network is behind a **TLS-intercepting proxy** (corporate security
appliance, e.g. Zscaler). Python doesn't trust the proxy's root CA by default.
This is a **config** issue, not a code bug — every HTTPS call (MLB, ESPN,
Airtable) is affected. Fix it by pointing Python at a CA bundle that includes
your proxy's root certificate:

- bash: `export REQUESTS_CA_BUNDLE=/path/to/corp-root-ca.pem`
- PowerShell: `setx REQUESTS_CA_BUNDLE "C:\path\to\corp-root-ca.pem"`

`requests` honors `REQUESTS_CA_BUNDLE` automatically — no code change needed.
Export your proxy's root CA from the OS trust store, or run the pipeline from a
network without TLS interception.

---

## Daily flow

1. **Intake** — put tonight's props in a file, one per line:
   `Player | Prop | Line | Platform`  (e.g. `Tarik Skubal | Strikeouts | 6.5 | PrizePicks`).
2. **Assemble** — `edge.pipeline.assemble_focus_set(props, project, context_for)`
   ties it together: it fetches verified stats (`edge.data.mlb`), projects with
   `edge.projection.*` (rate × volume → `P(over)`), builds packets with the line
   withheld, attaches the baseline lean, and pre-ranks to a focus set. Pass it
   `project`/`context_for` callables that wrap the live fetchers (injected so the
   orchestration stays testable).
3. **Reason** — hand the focus-set packets to **The Edge v3.0**
   (`the-edge-SKILL-v3.0.md`) in a Claude session. It blind-projects, reasons
   MLB-native, refutes itself, and emits Airtable-ready fields.
4. **Log** — picks → Airtable as `Pending` (`edge.airtable.AirtableClient.log_pick`).
5. **Grade (next day)** — `python -m edge.grade_run_cli` pulls box scores and
   writes Win/Loss/Push + the actual value back to Airtable.
6. **Calibrate** — every ~25 graded picks: fetch graded rows, map them with
   `edge.calibrate.picks_from_rows`, run `edge.calibrate.calibrate`, and read
   `format_report` — accuracy by edge type / prop type / confidence vs. the naive
   baseline. Suppress conclusions below 50 decided picks.

   For the **baseline benchmark** to populate, store the model's blind baseline
   lean at pick time in an Airtable `Baseline Lean` field (the assembler computes
   it onto `packet.meta.baseline_lean`; have the v3.0 skill emit it). Until that
   field exists, hit-rate/edge-type/calibration still work; only the
   model-vs-baseline column stays empty.

## Graduation bar (paper → real money)

≥ 50 graded BET-grade picks, hit rate ≥ ~57%, beating the season-average
baseline, confidence calibrated within ±7%, and positive CLV. See
`docs/superpowers/specs/2026-06-21-the-edge-mlb-accuracy-design.md`.

## Tests

`python -m pytest -q`  — all logic is unit-tested offline (no network needed).
