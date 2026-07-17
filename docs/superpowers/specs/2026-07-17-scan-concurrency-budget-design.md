# Scan concurrency + per-league budget — design

**Date:** 2026-07-17
**Status:** approved (design)
**Branch:** `claude/exciting-jemison-3c0845`

## Problem

The cloud `scan.yml` workflow (`python -m edge.scan`, `edge/scan.py:main` →
`edge.board.build_board`) hits its 20-minute `timeout-minutes` on full daytime
slates and gets cancelled, so `board.json` is never published to Vercel Blob and
the dashboard board goes stale. Last successful run was an overnight low-volume
slate (2026-07-16 04:51 UTC); daytime runs have been failing for a while.

**Root cause (confirmed by local profiling 2026-07-17):** `build_board`
(`edge/board.py:136`) enriches every prop in a plain sequential loop
(`for prop in props: enrich(prop)`), with no concurrency and a wall-clock cost
that scales with the slate:

- **MLB** (~3,186 props) → **> 9 min**. The projectable props (`Strikeouts`,
  `Hits`, `Total Bases`) each drive several sequential `statsapi.mlb.com` fetches
  per *unique player/team* (id, gamelog, team hitting, weather, platoon, hand,
  lineup, relief). Per-entity closure caches already dedupe within a league, but
  the hundreds of unique players still mean thousands of sequential HTTP
  round-trips.
- **WNBA** → **> 90s** (per-player `season_to_date_rates` network fetch).
- **CS2** → **> 90s** for only 139 props — dominated by a *single* slow
  `cs2_data.matches()` bulk fetch (bo3.gg is datacenter-hostile), not per-prop
  work; per-prop enrichment after the bulk load is pure Python.
- **LoL** → same shape as CS2 (one slow `lol_data.matches()` / Leaguepedia bulk
  fetch, then pure Python per prop).
- **Tennis** → bulk fetches once (scoreboard/mirror/elo) then a CPU-bound
  ~20k-replicate Monte-Carlo sim *per match* (cached), GIL-bound.

Summed across mlb+wnba+tennis+cs2+lol, the sequential total vastly exceeds 20 min.

## Goals

1. A full 5-league scan completes **well under 20 min** and `board.json`
   publishes with the current MLB slate.
2. **MLB output correctness is preserved** — `tests/test_scan_golden_mlb.py`
   stays byte-identical except intended additions.
3. One slow/flaky league (esports via bo3.gg / Leaguepedia) can **never** sink
   the whole board.
4. Ship reversibly: branch → PR → merge commit.

## Decision: esports stay in the cloud, budgeted

All five leagues remain in the cloud Feed-1 scan. CS2/LoL are protected by the
per-league wall-clock budget (below) rather than dropped, so they publish when
their sources cooperate and fail-soft skip when they don't. (Considered and
rejected: dropping cs2/lol from cloud entirely — keeps them out but loses cloud
coverage on the days their sources *are* reachable.)

## Design

### Component 1 — Concurrency in `build_board`

`build_board` gains parameters (all defaulted so existing callers/tests are
unaffected):

```
build_board(props, enrich, top_n=15, max_workers=1, budget_s=None, on_skip=None)
```

- **`max_workers=1` (default)** preserves the *exact* current sequential code
  path. The golden test — which calls `build_board(props, _enrich, top_n=TOP_N)`
  — is byte-identical by construction.
- **`max_workers > 1`** dispatches `enrich(prop)` across a pool of **daemon**
  worker threads draining an index queue. Threads are correct here because every
  per-prop cost is either network I/O (MLB/WNBA/esports bulk) or a
  `requests`-backed fetch, all of which release the GIL.
  - **Why daemon threads, not `ThreadPoolExecutor`** (refined during verification):
    the budget must be a *hard* wall-clock wall. `ThreadPoolExecutor` +
    `as_completed` only checks the deadline *after each future returns*, so a
    single enrich wedged in a slow/hung bulk fetch (the esports bo3.gg/Leaguepedia
    case) blocks the loop indefinitely — and the executor's atexit join would hang
    the whole `python -m edge.scan` process past the 20-min timeout, so the Node
    publish step never runs. Instead the main thread waits at most `budget_s` on a
    completion semaphore, then freezes results (a lock guards the write/freeze
    boundary); any still-running fetch is abandoned and reaped at interpreter exit
    because the workers are daemons. This is what guarantees the process exits and
    `board.json` publishes.
- **Order preservation (the byte-identical guarantee):** enrich results are
  collected into a list indexed by the prop's *original position*, never
  completion order. The existing `scored`/`skipped` assembly and
  `scored.sort(key=(rank_score, prerank), reverse=True)` then run unchanged on
  results in original input order. Python's sort is stable, so ties resolve
  identically to the sequential path → identical board regardless of thread
  finish order.

`scan.main` passes `max_workers` from a module constant:

```
SCAN_MAX_WORKERS = int(os.environ.get("EDGE_SCAN_WORKERS")
                       or min(16, (os.cpu_count() or 4)))
```

### Component 2 — Thread-safe enricher caches (single-flight)

The `make_enricher` (MLB) and `make_wnba_enricher` closures use check-then-set
caching (`if key not in cache: cache[key] = fetch()`) and one-time load flags
(`_load_schedule`'s `sched["loaded"]`, WNBA's `_lines`/`_injuries`, tennis's
`_scoreboard`/`_mirror`/`_elo`). Under a thread pool these race — duplicate
fetches (wasteful) or, worse, a *partially populated* schedule/lines dict read by
another thread (an MLB-correctness risk: a hitter could miss its opponent context
and project against neutral factors).

Introduce a small **single-flight cache helper** in `edge/scan.py`:

```
class _SingleFlight:
    """Thread-safe memoize. Same key -> one fetch shared across threads;
    different keys -> fetches run concurrently. The fetch runs OUTSIDE the lock
    so it never serializes independent lookups. Fail-soft: an exception in fetch
    is cached as the supplied default (mirrors the existing try/except-to-neutral
    behavior) and logged by the caller's own fetch wrapper."""
    def get(self, key, fetch, default): ...
```

- Replaces the ~10 repetitive `_cache_get`-style blocks in `make_enricher` with
  one helper call each → **net less code**, plus safety.
- One-time loaders (`_load_schedule`, `_lines`, `_injuries`, `_mirror`, `_elo`,
  `_scoreboard`, LoL/CS2 `_rows`, tennis `sim_cache`) are guarded so the
  populate-then-publish is atomic to other threads (double-checked locking).
- Behavior with `max_workers=1` is identical to today (single thread never
  contends), so the sequential path — and the golden test — is unchanged.

### Component 3 — Per-league wall-clock budget

- **Global scan deadline:** `EDGE_SCAN_BUDGET_S` (default **840s = 14 min**),
  read once in `main`. Leaves ~6 min headroom under the 20-min GH timeout for
  checkout / pip install / node setup / blob publish.
- In `main`'s per-league loop, each league receives
  `budget_s = max(30, deadline_epoch - now)` — bounded by the time remaining
  before the global deadline. A slow league consumes its share but can never
  push the total past the deadline; later leagues simply get less time. (30s
  floor so the last league still attempts a slice rather than instant-skipping.)
- Inside `build_board`, when `budget_s` is set and elapses, props not yet
  enriched are **emitted as skipped** via `build_board_entry(prop, {"skip_reason":
  "budget_exceeded"})` — they still appear in the board (unprojectable), never
  silently dropped. Already-dispatched futures are allowed to finish. A **loud
  log** prints: `[build_board] budget {budget_s}s exceeded: N/{total} props
  skipped (budget_exceeded)`.
- **`on_skip` callback** lets `main` tally per-league skip counts for the
  envelope health flag without `build_board` importing envelope concerns.

Enrichment is dispatched in input order. Ranking props ahead of budget cannot be
done pre-enrichment (edge is derived from the projection), so "highest-ranked
first" is not achievable literally; the budget instead guarantees the board
publishes with whatever completed, MLB first (it is the first league in
`_feed1_leagues` order and the primary slate).

### Component 4 — Envelope health flag

`board_envelope(entries, source_counts, season, generated_at, slate=None,
health=None)` gains an optional `health` param. When `health` is falsy it is
**omitted from the document entirely** → the MLB golden envelope (which calls
`board_envelope` with no `health`) is byte-identical. When populated (some league
tripped its budget), the envelope carries:

```
"health": {"mlb": {"budget_exceeded": 12}, ...}
```

so the dashboard can render a partial/stale indicator.

## Testing

- **Golden preserved byte-identical** — defaults (`max_workers=1`,
  `budget_s=None`, `on_skip=None`, `health` omitted-when-clean) mean
  `test_scan_golden_mlb._generate()` output is unchanged. This test is edited
  only if an intended additive change requires it (not expected).
- **New tests** (`tests/test_scan_concurrency.py`):
  1. `build_board(props, stub, max_workers=8)` output is byte-identical
     (`json.dumps(sort_keys=True)`) to `max_workers=1` on the same slate —
     order-preservation proof, including a tie in `rank_score`.
  2. A `budget_s` that trips mid-run (stub enrich sleeps) marks the un-enriched
     tail `skip_reason="budget_exceeded"`, fires `on_skip`, and those entries
     have `projectable=False`.
  3. `_SingleFlight` under concurrent access for one key fetches exactly once;
     for distinct keys fetches run concurrently (fetch-count + timing assertion).
  4. `board_envelope(..., health=None)` omits the key; `health={...}` includes it.
- Existing suite (`test_board.py`, `test_leagues.py`, projection tests) must stay
  green.

## Files touched

- `edge/board.py` — `build_board` params + concurrent/budgeted execution;
  `board_envelope` optional `health`.
- `edge/scan.py` — `_SingleFlight` helper; refactor enricher caches onto it;
  `SCAN_MAX_WORKERS`; global deadline + per-league budget wiring in `main`;
  pass `health` to `board_envelope`.
- `tests/test_scan_concurrency.py` — new.
- `tests/test_scan_golden_mlb.py` — unchanged unless an intended addition forces it.

## Verification

Run a full local 5-league scan (`python -m edge.scan`, no `--publish`) and
confirm it completes well under 14 min with tonight's MLB slate present in
`board.json`. Confirm `pytest tests/test_scan_golden_mlb.py` and the new
concurrency tests pass.

## Reversibility

Branch → PR → merge commit → deploy. No destructive changes; all new params are
defaulted off.
