# The Edge — Slip Builder (Build ③) — Design

## Purpose

A post-reasoning tool to assemble real-money DFS slips from picks the user has
already vetted through the The Edge reasoning skill. The skill decides *what* to
believe (per-prop, independently); the Slip Builder helps **place** those picks well —
accounting for **leg correlation** and **cross-book pricing**, the two things the skill
deliberately leaves out (it "does not predict parlays" and "does not adjust confidence
based on odds").

**Shape: Evaluator.** The user assembles a candidate slip; the tool informs (best book,
correlation, EV). It does *not* auto-pick legs. EV is **informational only**, because
`my_P` / Confidence is not yet calibration-validated — optimizing on it would be
optimizing noise. (A calibration view is a separate, later build.)

## Workflow context

1. Automated scan → `board.json` → dashboard board (focus props carry `edge.by_platform`).
2. User runs the focus props through the The Edge skill → per-prop best bets → logged to
   the Airtable **Picks** table (Confidence %, Direction, Line, Team/Opponent, Result).
3. **Slip Builder (this build)** → assemble slip(s) from the vetted picks → hand to the
   existing **Ledger** (Build 2a) → **auto-settle** (Build 2b).

## Data sources & join

| Source | Provides | Lacks |
|---|---|---|
| **Board** (`loadBoard()`) | focus legs + per-platform payout multipliers + edges (fresh, today's slate) | the skill's Confidence |
| **Picks table** (new read-only `GET /api/picks`) | Confidence %, direction/line, team+opponent (→ correlation), graded history | DFS payout multipliers |

The board is the **base** list of selectable legs; skill Confidence is **overlaid** from
Picks, matched by `player + prop_type + line` on the same slate (today's Game Date).

**Graceful degradation (the user's condition).** If a focus leg has no logged pick
(skill not run, or a logging miss), it still appears — flagged *"no logged pick — run
through skill"* — and falls back to the board's own probability. A missed Airtable log
never blocks slip-building; it only loses the confidence overlay for that leg. The
Builder also surfaces a *"focus props with no logged pick"* list so logging gaps are
visible rather than silent.

## Components

1. **`GET /api/picks`** (`app/api/picks/route.ts` + a read fn in `lib/airtableServer.ts`):
   server-only read of today's Picks (filter Game Date = today), returns
   `{ player, prop_type, line, direction, confidence, team, opponent, result }[]`.
   Mirrors the existing `server-only` Airtable pattern; no new write path.
2. **`lib/slipBuilder.ts`** (pure, unit-tested):
   - `overlayConfidence(boardLegs, picks)` — join board legs ↔ skill confidence by
     player+prop+line; mark un-matched legs.
   - `bestBook(leg)` — platform with the best edge/payout from `edge.by_platform`.
   - `gameKey(leg)` / `correlationGroups(legs)` — group legs by game (unordered
     team/opponent pair); flag groups with ≥2 legs as correlated.
   - `trueAllHitProb(legs, haircut)` — ∏ per-leg P(hit), with a configurable correlation
     haircut applied within same-game groups (documented default; an honest
     approximation, not a fitted model).
   - `slipEV(stake, multiplier, allHitProb)` — `allHitProb·(stake·multiplier) − stake`
     for Power; Flex partial tiers folded in via the `ledger.ts` tables.
   - `routePlan(legs)` — group selected legs by `bestBook`; identify single-bet
     candidates (Fliff/Rebet/Onyx) where a leg's straight american price beats its slip
     contribution.
3. **`components/Builder.tsx`** + a **"Builder"** tab (4th tab in `ViewToggle` /
   `DashboardShell`): focus-leg picker with the Confidence overlay; live correlation
   flags; cross-book routing/grouping; an EV readout (including the marginal EV of the
   next leg — the **4-pick trap**); a **"Send to Ledger"** action that reuses
   `POST /api/bets`.

## Key decisions

- **Probability = skill Confidence %** (from Picks) as per-leg P(hit); fallback to the
  board's `projection.prob_over` when no logged pick. The active source is labeled per leg.
- **Correlation = flag + one adjustable haircut** within same-game groups. Not a rigorous
  joint model — we lack true correlation coefficients, and a fake-precise number would
  mislead. Presented as "correlation-adjusted (approx)."
- **Cross-book** — per leg, the best-priced book; the Builder groups selected legs by book
  (a real slip is one app), shows each per-book sub-slip's multiplier/EV, and flags legs
  better as a straight single on Fliff/Rebet/Onyx.
- **Surface = a new "Builder" tab** beside Ledger; the quick-entry BetForm stays intact.
- **Write path** — a chosen slip is handed to the existing `POST /api/bets` (2a); it flows
  into the Ledger + 2b auto-settle unchanged. No new Airtable shape.

## Testing

- `lib/slipBuilder.ts` pure functions (vitest): join, bestBook, correlation grouping,
  `trueAllHitProb` haircut, `slipEV`, `routePlan`.
- `GET /api/picks`: server read with injected fetch/env (mirrors `airtableServer` tests;
  `vi.mock("server-only")`).
- Component is light; the logic lives in `slipBuilder.ts`.

## Scope (YAGNI)

- **In:** evaluator builder, board+Picks join with graceful overlay, correlation
  flag+haircut, cross-book routing, EV readout, send-to-Ledger.
- **Out (future, separate builds):** auto-recommender / optimizer; a fitted correlation
  model; the calibration view; bankroll / Kelly sizing; live scraping of Fliff/Rebet/Onyx
  odds (uses only what the board already carries).

## Dependencies & risks

- **Depends on** the skill logging picks to the Airtable Picks table — mitigated by the
  board-base + graceful overlay above.
- **EV uses un-validated Confidence** → informational only; the calibration view (separate)
  is the eventual validator.
- Board↔Picks matching is by `player+prop+line` on the same slate; a mismatch degrades to
  "no logged pick" rather than erroring.
