# The Edge — Market EV Feed (Feed 2) — Design

*2026-07-06 · brainstormed and approved in-session · sub-project B of the three-feed program (B: market EV → A: dashboard redesign → C: live EV)*

## Goal

A second, fully independent betting feed: pure market math, no model, no skill. Scrape sportsbook player-prop odds, devig to a consensus true probability, compare against PrizePicks/Underdog breakevens, and surface "+EV regardless of what our model thinks" plays in **its own dashboard section**, with bets tagged so each feed's ROI reports separately. The prediction workflow (Feed 1) is untouched and unaware of this feed.

**Constraints (user-set):** free-only (scraping public book endpoints approved — read-only, fail-soft, pluggable; enforcement realism = IP blocks, so the same CLI must run locally as fallback). Entirely separate dashboard section, not blended into the board/reasoning surfaces.

## Architecture (approved: own robot)

```
DK public API ─┐  (pluggable scrapers, each fail-soft)
Pinnacle guest ┴─► edge/ev.py (pure: devig, consensus, join, edge)
                        │  via edge/ev_run_cli.py (network)
                        │  run by .github/workflows/ev.yml (every 30 min, scan window; local fallback)
                        ▼
        ev_board.json → Vercel Blob (stable path + timestamped archive copy)
                        ▼
        dashboard: Market EV section (own nav destination) + Log bet → Bets table (Feed = market-ev)
```

Same isolation pattern as clv/grade: the scrapey engine can die without touching the board. PP/UD lines come from the existing scan fetchers (UD open everywhere; PP works from CI).

## Components

### 1. `edge/ev.py` (pure)

- **Devig:** for a two-sided book market (Over −130 / Under +100 → implied 56.5% + 50.0% = 106.5%), strip vig multiplicatively: `p_true = p_over_implied / (p_over_implied + p_under_implied)`. One-sided markets are skipped — never guess the vig.
- **Consensus:** where ≥2 books price the same player+prop at the same line, average the devigged probabilities; a single healthy book still yields a consensus, labeled with its source count.
- **Join:** to PP/UD props on the normalized `player|prop_type` key (the system-wide convention), then **exact line match required** for a headline edge; near-matches (book line ≠ DFS line) are carried as flagged, informational rows with no edge number.
- **Edge:** `market_edge = consensus_p − dfs_breakeven` using the existing `edge/odds.py` breakeven math (PP flat, UD per-side multiplier). Rows sorted by edge; ≥ +3.0 pts is the highlight threshold (display constant, not a filter).
- **Output envelope:** `{generated_at, sources: {dk: {ok, fetched_at, props}, pinnacle: {...}}, unmatched_count, props: [{player, prop_type, side, dfs_platform, dfs_line, dfs_breakeven, consensus_p, market_edge, books, line_match, book_line}]}`.

### 2. Scrapers (pluggable, each independently fail-soft)

- `edge/data/dk.py`, `edge/data/pinnacle.py`, and `edge/data/fanduel.py`: pure parsers (fixture-tested) + thin fetchers, the codebase's standard split. Browser-like headers; endpoints discovered/verified empirically during implementation (DK 403'd a plain local client in probing; may pass from CI or need header work — Pinnacle guest API and FanDuel's public web API are the other two; MLB first). Sharpness rationale: Pinnacle = sharp reference where it prices; FanDuel = sharpest US retail prop trader; DK = deepest coverage. Consensus = simple mean for v1; weighting deferred until source-health data exists. BetOnline/Bookmaker (sharp, offshore, heavily bot-protected) are parked, not v1.
- A dead source = `ok: false` in the envelope, consensus proceeds from the survivors; **zero** sources = the CLI still publishes an envelope with all-dead health so the dashboard shows staleness honestly. Blocked scrapers are expected weather: workflow exits 0 with health flags; unexpected exceptions exit non-zero.

### 3. `ev.yml` + local fallback

- Schedule: every 30 min, noon–11:30 pm ET (mirror scan.yml's cron), plus `workflow_dispatch`. Secrets: `BLOB_READ_WRITE_TOKEN` only.
- `python -m edge.ev_run_cli` behaves identically locally (for the night GitHub's IPs are blocked); publishes `ev/ev_board.json` (stable) + `ev/archive/<stamp>.json` (evaluation history) via the Blob REST pattern already in `clv_run_cli`.

### 4. Dashboard — Market EV section (own top-level nav destination)

- Reads `ev_board.json` from Blob (server route, same pattern as `loadBoard`).
- Ranked table: player/prop/side · DFS line@platform · consensus % (with book count) · breakeven % · **market edge pts** (≥ +3.0 highlighted) · line-match flag. Header: "as of <time> ET" freshness + per-source health chips (DK ✓ · Pinnacle ✗) + unmatched count.
- **Bet flow:** pick'em platforms require 2+ legs, so the section carries its own minimal slip strip (fully separate from the Builder): checkbox-select 2–6 rows → platform/stake → **Log slip** → existing `POST /api/bets` with the new `Feed` field. Slip win probability = product of the legs' consensus probabilities (market math end to end); EV via the existing `ledger.ts` multiplier tables. Mixed-platform selections are blocked with the same not-offered guard pattern the Builder uses.
- Exact placement/visual language deferred to the redesign spec (sub-project A); this spec only requires: own destination, not a child of the board.

### 5. Feed attribution (Bets table)

- New field `Feed` (singleSelect: `reasoning` / `market-ev` / `live-ev`), provisioned programmatically via the established Metadata-API pattern. Builder saves default to `reasoning`; EV section saves `market-ev`; `live-ev` reserved for sub-project C.
- Ledger gains a feed filter; `summarizeLedger` runs per feed. Settlement (`settle.yml`) is feed-agnostic and unchanged.

## Failure handling

| Case | Behavior |
|---|---|
| One book blocked/changed | Chip ✗, consensus from survivors (labeled with book count) |
| All books blocked | Stale banner over last good list; never blank, never crash; workflow still green |
| One-sided market | Prop skipped (can't devig half a market) |
| Join name variants | Normalized matching; `unmatched_count` surfaced in the header |
| Book line ≠ DFS line | No headline edge; flagged informational row |
| Blob publish fails | Non-zero exit (unexpected), retried next cycle; dashboard keeps last good file |

## Evaluation (strictest first)

1. **Tagged ledger ROI** (`Feed = market-ev`), same 50-settled-slips graduation bar before conclusions.
2. **Retro feed-CLV:** archived `ev/archive/*.json` + the existing `lines/` closing archive make "did EV calls beat the close?" computable later over every call ever made, bet or not. Banked now, analyzed when sample exists.
3. **Head-to-head with Feed 1:** agreements/collisions between the EV list and skill picks are recoverable from the two archives; answers whether the feeds find the same edge or different ones.

## Testing

- **Python:** devig arithmetic (known odds → known p_true), one-sided skip, consensus averaging + single-book labeling, exact-vs-near line matching, edge math against `edge/odds.py` breakevens, envelope health flags with dead sources; DK/Pinnacle parsers on fixtures.
- **TypeScript:** EV table rendering states (fresh/stale/degraded sources), Log-bet payload carries `Feed: "market-ev"`, ledger feed filter math.
- **Live smoke (implementation-time):** run the CLI from CI and locally; document which sources pass from where; if DK is dead from both, ship Pinnacle-only and note it.

## Out of scope

Live EV (sub-project C — reuses this devig engine on a seconds clock). Dashboard redesign (sub-project A — houses this section). Paid odds feeds. Auto-bet placement (never). Non-MLB sports (keys stay sport-agnostic; NBA when season starts). Model/skill columns in the EV table (feeds stay separate by user decision).
