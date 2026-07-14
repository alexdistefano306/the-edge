# The Edge — Pick-Log Store Migration: Airtable → Supabase

**Status:** design — awaiting build
**Date:** 2026-07-14
**Trigger:** Airtable's free-plan API-call cap is exhausted ("ran out of airtable api"), breaking the pick-logging + grading + dashboard read path.
**Recon:** the Airtable-touchpoint recon (2026-07-13) mapped every read/write; this spec is grounded in it.

---

## 1. Goal

Replace Airtable as the pick-log system of record with **Supabase (free-tier hosted Postgres)**, with **no behavior change** for the grading/settlement/CLV/scorecard logic, the dashboard, or the skill's logging UX — only the storage backend and the write credential change.

## 2. Why Supabase (not local SQLite)

The store is read/written by three consumers that are **not co-located**:
- **Cloud cron automation** — GitHub Actions `grade.yml` / `settle.yml` / `clv.yml` (Python, `secrets.AIRTABLE_API_KEY`).
- **The Vercel-hosted dashboard** — `dashboard/lib/airtableServer.ts` (server-side reads + Bets writes).
- **The Claude-Desktop skill** — logs picks via a Cowork Airtable MCP.

A local SQLite file is unreachable by the GitHub-Actions crons and the Vercel dashboard, so it would silently break the always-on automation. The store must be **cloud-reachable**. Supabase fits: free tier (500MB, **no per-call cap** — Airtable's exact problem), a Python client, a JS client for the dashboard, PostgREST, and an official MCP for the skill's write path.

## 3. Architecture — shim-first, minimal blast radius

The recon confirmed the Python clients (`AirtableClient`, `BetsClient`, `PicksClvClient`) and the dashboard's `airtableServer.ts` are **thin adapters over a `{"id", "fields": {...}}` record shape**, and the real logic (`grade_run`, `settle_run`, `clv.score_pending`, `scorecard.build_scorecard`, dashboard `lib/eval.ts` / `lib/clv.ts`) is **storage-agnostic**. So:

- **Keep every client method name and return shape.** Swap only the backend behind the `open_table()` / `open_bets_table()` / `open_picks_table()` factories. `grade_run.py` / `settle_run.py` / `clv.py` orchestration and `scorecard.py` change **zero lines**.
- **Keep every `airtableServer.ts` exported function** (`listTodaysPicks`, `listPicksForDates`, `listAllPicks`, `listBets`, `createBet`, `updateBet`, `healthTimestamps`) — same names, same `SkillPick[]` / `Slip[]` return types (`fieldsToPick` / `fieldsToSlip`), swap the HTTP-to-Airtable body for the Supabase JS client. Preserve the **"never break the page → return empty + `error` string"** degrade contract.
- **Drop all Airtable Metadata-API schema provisioning** (`edge/clv_fields.py`, `edge/bets_fields.py`, and the `ensure_options`/`ensure_wnba_enums` schema parts of `edge/app_enums.py`) — replaced by one versioned SQL migration. Postgres columns are created once, not per-run. (The Key-Factors *vocabulary* stays an application-owned constant, as it already effectively is.)
- **The skill's write path** moves from the capped Airtable MCP to a Supabase write path (its official MCP, or a thin `log_pick`/`set_grade` wrapper), accepting **by-name fields** (drop Airtable's `fld…` field-ID indirection — Postgres has no field ids).

## 4. Schema (two Postgres tables, mirroring the recon's field inventory)

- **`picks`** (29 cols): `id` (uuid pk), `player, sport, prop_type, line, direction, result, pick_date, game_date, team, opponent, confidence_pct, bet_status, edge_score, odds, model_version, actual_value, notes, edge_type, key_factors (text[]), reasoning, blind_projection, reveal_delta, model_agreement, data_gaps_hit, model_p_over, baseline_lean, closing_line, clv, closing_captured_at (nullable timestamp)`. Enum-ish columns (`sport, direction, result, bet_status, edge_type, model_agreement, baseline_lean`) enforced by `CHECK` constraints or left to the app layer.
- **`bets`** (14 cols): `id` (uuid pk), `date, platform, play_type, size, legs (jsonb), stake, multiplier, potential_payout, result, hits, actual_pl, settled_by, feed, notes`.

Types are honest Postgres types (numeric/timestamp/text[]/jsonb) — the recon noted the `Closing Captured At = ''` text-sentinel hack disappears: use a real nullable `closing_captured_at` and simplify `clv.get_unscored`'s query to `WHERE closing_captured_at IS NULL AND line > 0 AND game_date IN (…)`.

## 5. Components / tasks (build order)

- **M1 — SQL schema + `edge/pick_store.py`.** The versioned `CREATE TABLE` migration + a Supabase-backed data layer exposing the client methods the recon enumerated: `get_ungraded(sport)`, `set_grade(id, result, actual)`, `get_pending()`, `parse_legs(record)`, `settle(id, result, hits, actual_pl)`, `get_unscored(dates)`, `write(id, patch)`, `log_pick(fields)`, plus the read used by scorecard (`won_lost_picks()` → `[{"id","fields"}]`). Config via `SUPABASE_URL` / `SUPABASE_KEY` env; gate: if unset, raise a clear "configure Supabase" error (Airtable is dead, no silent fallback). Tests: against a **mock Supabase client** (or a local Postgres if available) — no live creds in CI.
- **M2 — swap the Python factories.** Point `edge/airtable.py`'s `open_table`, `edge/bets.py`'s `open_bets_table`, `edge/clv_run_cli.py`'s `open_picks_table` at `pick_store`; delete the Metadata-API provisioning modules/calls. `grade_run`/`settle_run`/`clv`/`scorecard` untouched. Update the GitHub-Actions workflows' env from `AIRTABLE_*` to `SUPABASE_*`.
- **M3 — dashboard reader swap.** Replace `airtableServer.ts`'s Airtable HTTP with the Supabase JS client (`@supabase/supabase-js`), same exported fn signatures + `SkillPick`/`Slip` shapes + degrade contract; env `SUPABASE_URL`/`SUPABASE_ANON_KEY` in Vercel. `lib/eval.ts`/`lib/clv.ts`/components unchanged.
- **M4 — skill write path (v3.5 doc change).** Rewrite the skill's "AIRTABLE PICK LOG" section to log via the Supabase MCP / `log_pick` (by-name fields; the same 7 required fields per pick; Key-Factors vocab unchanged); update the runbook + rebuild the `.skill` ZIP. **Human re-uploads** it.

## 6. One-time data migration (human, optional)

Existing Airtable history (picks + bets) is exportable from the Airtable **UI** as CSV (no API needed — sidesteps the cap) and importable into Supabase (a small `import_csv` helper or Supabase's CSV import). If the user doesn't care about historical rows, skip — the store starts fresh.

## 7. Human steps (I cannot do these — accounts/credentials)

1. Create a free Supabase project.
2. Run the M1 SQL migration in Supabase (I provide the SQL / a `psql` one-liner).
3. Set `SUPABASE_URL` + service key in **GitHub Actions secrets**, and `SUPABASE_URL` + anon key in **Vercel** env.
4. Add the Supabase MCP to Claude Desktop (replacing the Airtable MCP).
5. Re-upload the v3.5 `.skill` bundle.
6. (Optional) CSV-export Airtable history → import to Supabase.

## 8. Out of scope

Feed-1 board publishing (`publish.py` → Vercel Blob, unrelated), `scorecard.json`/`board.json` Blob reads (unchanged), the `edge/ledger.py` payout math (no Airtable), and any LoL/model work (parallel track, disjoint files).

## 9. Alternative considered

**Neon** (pure Postgres, also free) — rejected as primary because Supabase ships a first-class MCP + JS/Python clients out of the box, which the skill's write path and the dashboard need with less glue. **Fully-local (SQLite + move crons/dashboard local)** — rejected: it would flip the whole project's cloud-automation posture and lose always-on grading + remote dashboard access, for no benefit over a no-cap free cloud DB.
