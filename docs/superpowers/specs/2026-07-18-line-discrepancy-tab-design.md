# Line Discrepancy Tab — Design

**Date:** 2026-07-18
**Status:** Approved (design approved in-session; spec pending user review)
**Feeds:** Feed 2 (Market EV run) computes; dashboard renders.

## Problem

When most books hang one line on a prop and a single book is off — five books at
Points 16.5, PrizePicks alone at 18.5 — the off book is mispriced and the
direction is obvious (under 18.5 at PrizePicks). The Edge fetches every book's
lines on every EV run today but throws the cross-book view away: EV rows keep
only the nearest `book_line`. `edge.sources.lines_by_player_stat` (the exact
grouping helper this needs) has existed since the sourcing layer was written and
is used only by tests. This is distinct from the shipped line-gap *translation*
tier (PR #74), which prices a DFS line off the sharp consensus; this feature
surfaces raw line *disagreement between books* as its own signal.

## Goals

- A **Line Discrepancy tab** in the dashboard showing, per qualifying prop: the
  prop, each book's line, the consensus, the outlier book(s), the delta, and the
  implied direction — ranked strongest signal first.
- Computation in Python at EV-run time, shipped in the envelope. No new fetches,
  no new workflows, no new health lanes.
- Works identically in cloud (`ev_run_cli`) and local (`ev_run_local`) runs; the
  local run simply contributes more book columns (browser DK, OnyxOdds).

## Non-goals (deferred)

- **Notifications/alerts** for discrepancies or EV: explicitly deferred until
  odds polling is faster. The approved **card layout**
  (`assets/generated/line-discrepancy-cards-v2.png`) is reserved as the future
  alert unit.
- Odds/price disagreement (same line, different juice). Line values only.
- Historical tracking of line movement.

## Approach (chosen: A)

Compute in Python at EV-run time and emit a `line_board` section in
`ev_board.json`. Rejected: (B) client-side computation in the dashboard —
untested logic in React plus a raw-line payload dump; (C) a separate CLI +
workflow — a third pipeline for data the EV run already holds in memory.

## Computation (`edge/discrepancy.py`, pure)

Input: the per-league book rows (Pinnacle, FanDuel, DK) and DFS/app boards
(PrizePicks, Underdog, ParlayPlay, Rebet, ProphetX, OnyxOdds local) the EV run
already fetched, before consensus/devig. Kalshi is excluded — see step 2.

1. **Group** by (league, player, prop_type) across all sources —
   `lines_by_player_stat` extended with league + platform identity.
2. **One line per book:** a book quoting multiple lines for the same player+stat
   (alt ladders, PP goblins/demons) is represented by its **median** line.
   Kalshi contributes no line column (it prices DFS lines; it has no line of its
   own to disagree with).
3. **Consensus:** the modal line value. **Outliers:** books off the mode.
4. **Qualify** (all required):
   - ≥ 3 books quoting the prop;
   - modal line held by ≥ 2 books AND strictly more than any competing value
     (3 books at 3 different lines = scattered → skipped);
   - every outlier ≥ 0.5 off the mode.
5. **Direction semantics** — who the outlier is changes the meaning:
   - Outlier is an **app/DFS board** → `kind: "bet"`: bet toward consensus at
     that book (outlier line > consensus → UNDER there; < → OVER).
   - Outlier is a **sharp book** (Pinnacle/FanDuel/DK) → `kind: "sharp_move"`:
     informational — the lone sharp is usually right and the pack stale; no bet
     pill. Sharp/app identity comes from the existing registry split
     (`edge.apps.APPS` + PP/UD are apps; the book-consensus sources are sharp).
6. **Ranking:** agree-count desc (5-vs-1 beats 3-vs-1), then relative delta
   (Δ ÷ max(consensus, 0.5)) desc — so 1.0 off Total Bases 1.5 outranks 1.0 off
   Total Games 21.5.

## Envelope

`ev_board.json` gains a top-level `line_board` list (envelope version bump per
the existing convention), one entry per qualifying discrepancy:

```json
{
  "league": "wnba", "player": "Sabrina Ionescu", "prop_type": "Points",
  "lines": {"pinnacle": 16.5, "fanduel": 16.5, "dk": 16.5,
             "underdog": 16.5, "prizepicks": 18.5},
  "consensus": 16.5, "agree": 4,
  "outliers": [{"book": "prizepicks", "line": 18.5, "delta": 2.0,
                 "kind": "bet", "side": "under"}]
}
```

No new health lanes: `line_board` derives from already-health-tracked sources.
An empty list is a valid, honest result.

## Dashboard

New **Line Discrepancy** tab (peer of Market EV), rendering the approved matrix
mockup (`assets/generated/line-discrepancy-matrix-v2.png`):

- One row per entry; fixed book column order: sharps first (Pinnacle, FanDuel,
  DK), then apps (PrizePicks, Underdog, ParlayPlay, Rebet, ProphetX, OnyxOdds).
  Columns
  for books absent from the whole board are hidden (cloud board hides Onyx until
  a local run publishes).
- Cells: monospace line values; **amber** outlier cells; dim dash where a book
  doesn't hang the prop.
- Right side per row: consensus, mini **clustering strip** (dots bunched at
  consensus, amber dot at the outlier, values labeled), Δ, and either a
  green/red **bet pill** ("UNDER 18.5 @ PrizePicks") or an amber **SHARP MOVE**
  badge.
- League filter identical to Market EV's. Data comes from the same blob fetch
  Market EV already performs — one fetch, two tabs.
- **Book identity: real logos.** Brand marks stored as static assets under
  `dashboard/public/books/` (sourced once from each book's public site
  favicon/press assets during implementation). Rendered as small circular chips
  in column headers; `onError` falls back to a brand-colored two-letter
  monogram chip so a missing/broken asset degrades gracefully, never breaks the
  table.

## Testing

- `tests/test_discrepancy.py`: mode/median rules, every qualify rule's boundary
  (2 books, tied modes, 0.5 delta), both direction kinds, multi-outlier rows,
  ranking order, empty input.
- Envelope: `line_board` present + shape-stable in `ev_run_cli` build tests
  (monkeypatched fetchers, existing pattern).
- Dashboard vitest: sort/format helpers + logo-fallback behavior.
- Feed 1 (scan/board/golden) untouched by construction.

## Rollout

Branch → PR → merge → cloud `ev.yml` publishes `line_board` on its next cycle;
dashboard deploy renders the tab. Local runs enrich with DK-browser + Onyx
columns whenever the user runs them.
