# The Edge — Betting Layer Build ② (Real-money slip ledger) — Design

*Date: 2026-06-24. Status: approved design, ready for implementation plan.*

Parent: `docs/superpowers/specs/2026-06-23-the-edge-betting-layer-design.md` (Build ②).
Memory: [[the-edge-betting-layer]].

---

## Context

Build ② answers the question Build ① can't: **"am I actually profitable?"** — distinct from the
paper-grading loop's *"is the model accurate?"*. It records the **real bets you place**, tracks
real dollars, and settles them.

### Decisions locked (during design)
- **Storage:** a new **Airtable "Bets" table** (system of record, alongside Picks). Real money
  stays separate from the paper Picks table.
- **Unit:** the **slip** (a multi-leg bet), not the leg — that's how DFS pays and the only way to
  compute true $ P/L.
- **Entry:** a **dashboard form**.
- **Automation:** **Smart MVP + auto-settle + manual override** — click legs from the board,
  auto-compute the multiplier, auto-settle from box scores, with a manual override safety net.

---

## Data model — Airtable "Bets" table

One record per slip:

| Field | Type | Notes |
|-------|------|-------|
| `Date` | date | when placed |
| `Platform` | single select | PrizePicks / Underdog / Sleeper / ParlayPlay / Fliff / Rebet / Onyx |
| `Play Type` | single select | Power / Flex (single-bet books → Power of size 1) |
| `Size` | number | leg count (2–8) |
| `Legs` | long text (JSON) | `[{player, prop_type, line, side, odds, multiplier, edge}]` |
| `Stake` | currency | dollars risked |
| `Multiplier` | number | auto-computed at entry (settled multiplier may differ for Flex) |
| `Potential Payout` | currency | `stake × multiplier` (total returned on a full hit) |
| `Result` | single select | Pending / Win / Partial / Loss |
| `Hits` | number | legs that hit (filled at settle) |
| `Actual P/L` | currency | `payout − stake` (win/partial) or `−stake` (loss); 0 while Pending |
| `Settled By` | single select | auto / manual |
| `Notes` | long text | optional |

The `Legs` JSON is sourced from the board's Build-① edge data, so each leg already carries its
`odds`/`multiplier`/`edge`.

---

## Flow

### 1. Entry — dashboard form (`BetForm`)
- **Pick legs from tonight's board** (focus or board view) — each click adds a leg pre-filled
  with player, prop, line, side, odds, `payout_multiplier`, edge. (A "manual leg" escape hatch
  covers props not on tonight's board.)
- Choose **Platform** and **Play Type** (Power/Flex).
- The form **auto-computes the multiplier** from the payout tables below (size + play type, and
  for Underdog the product of each leg's `payout_multiplier`).
- Enter **Stake** → shows **Potential Payout**.
- **Save** → `POST /api/bets` (Next.js route handler) → creates an Airtable record as **Pending**.

### 2. Auto-settle — Python, GitHub Actions (`settle.yml`, daily after games)
- Read **Pending** slips from Airtable.
- Grade each leg from box scores (reuse `edge/grade_run` logic): hit / miss / ungradeable.
- If any leg is ungradeable (postponed, no box score yet) → leave the slip Pending, log loudly.
- Compute the slip result (see settlement below): `Result`, `Hits`, settled multiplier, `Actual P/L`.
- Write back to Airtable, set `Settled By = auto`.

### 3. Override — dashboard ledger view
- Edit a slip's `Result` (and P/L recomputes, or accept a manual P/L) → `PATCH /api/bets/:id` →
  writes back, sets `Settled By = manual`. Safety net for wrong auto-grades or ungradeable legs.

### 4. Ledger view — dashboard (`Ledger`)
- All slips with status; **running real P/L, ROI (P/L ÷ total staked), and W–L–P record**;
  filter by platform / date / pending-vs-settled.

---

## Multiplier + settlement (table-driven)

Payout tables (constants in `edge/ledger.py`; PrizePicks Power & Underdog Standard already exist
in `edge/odds.py`):

**PrizePicks** — Power: `{2:3, 3:6, 4:10, 5:20, 6:25}`; Flex (all-correct): `{3:3, 4:6, 5:10, 6:12.5}`.
**Underdog** — Standard: `{2:3.5, 3:6.5, 4:10, 5:20, 6:35, 7:65, 8:120}`;
Flex 0-loss: `{3:3.25, 4:6, 5:10, 6:25, 7:40, 8:80}`;
Flex 1-loss: `{3:1.09, 4:1.5, 5:2.5, 6:2.6, 7:2.75, 8:3}`;
Flex 2-loss: `{6:0.25, 7:0.5, 8:1}`.

**`multiplier_for(platform, play_type, size, leg_multipliers)`** — base from the table; for
Underdog multiply by `∏ leg_multipliers` (each leg's `payout_multiplier`). PrizePicks standard
legs are 1.0x.

**`settle_slip(platform, play_type, size, misses)`** →
- **Power:** `misses == 0` → Win, payout = `stake × multiplier`; else Loss, P/L = `−stake`.
- **Flex:** look up the payout factor for `(platform, size, misses)`; `0 misses` → Win,
  partial-but-positive → Partial, factor `0` or no row → Loss. P/L = `stake × factor − stake`.
- **Single-bet books** (Fliff/Rebet/Onyx): treated as Power, size 1, multiplier from the leg's
  decimal odds.

---

## Components & infra

- **Airtable:** create the "Bets" table (via Airtable API/MCP) in base `appZnLemex9T5mqfj`.
- **Vercel env:** add the Airtable API key (`AIRTABLE_API_KEY`) as a Vercel project env var so the
  route handlers can write (CLI: `vercel env add`).
- **Next.js routes:** `POST /api/bets` (create Pending), `PATCH /api/bets/:id` (override) — server
  handlers holding the key server-side; never expose it to the client.
- **Python:** `edge/ledger.py` (`multiplier_for`, `settle_slip`, payout tables) + a settle CLI
  (`python -m edge.settle_ledger`) + `.github/workflows/settle.yml`.
- **Dashboard:** `BetForm` (leg picker + platform/play-type + stake → payout), `Ledger` view/tab,
  `lib/ledger.ts` (multiplier mirror for live preview + P/L helpers).

---

## Build order (each independently testable)

- **2a — Manual ledger:** Airtable table + Vercel env + `POST/PATCH` routes + `BetForm` +
  `Ledger` view + manual settle/override + `multiplier_for`. A fully working ledger you operate by
  hand.
- **2b — Auto-settle:** `edge/ledger.py.settle_slip` + leg grading + the settle CLI + `settle.yml`.
  Layers on top; manual override remains the fallback.

---

## Testing

- `edge/ledger.py`: `multiplier_for` (PP Power, UD Standard with leg multipliers, single-bet) and
  `settle_slip` (Power win/loss; UD Flex 0/1/2-loss → Win/Partial/Loss + correct P/L). Pure, unit.
- Route handlers: input validation + the Airtable create/patch payload shape (mock the Airtable
  client; no live calls in tests).
- Dashboard: `lib/ledger.ts` multiplier/P-L helpers (Vitest); `BetForm` payout preview.

---

## Deferred / open

- **PrizePicks Flex partial-payout rows** (1-miss etc.) were not provided — PP **Power** and
  Underdog **Standard/Flex** settle fully; **PP Flex** partial settlement is gated on that table
  (entry still works; auto-settle of a PP Flex falls back to "needs manual settle" until supplied).
- **Per-leg multiplier inside Flex** — Underdog's Flex tables assume 1.0x legs; exact interaction
  of discounted/boosted legs with miss-count payouts is a refinement (first cut uses the base flex
  factor; override covers discrepancies).
- **Correlated-pick payout adjustments** (Underdog reduces payout for correlated legs) — deferred.
- **Auto-settle cadence** — start with one daily run; tighten later if needed.
