# The Edge — Three-Feed Program (Master Design)

*2026-07-06 · consolidates the full program approved in-session: Feed 2 (Market EV), the dashboard redesign, and Feed 3 (Live EV) — one document so nothing is forgotten between builds. Feed 2's detailed spec lives in `2026-07-06-the-edge-market-ev-feed-design.md` and is summarized here; A and C are specified fully here.*

## Program map & build order

| # | Sub-project | Spec | Status |
|---|---|---|---|
| B | **Feed 2: Market EV** — own robot (`ev.yml`), DK/Pinnacle scrape → devig → consensus vs PP/UD breakevens, own dashboard section, `Feed` attribution field | `2026-07-06-the-edge-market-ev-feed-design.md` | approved, build first |
| A | **Dashboard redesign** — three feed workspaces + shared Ledger/Eval, status bar, feed color-coding | this doc §A | approved, build second |
| C | **Feed 3: Live EV** — local game-night engine (UD live + book live + GUMBO), alert-first workspace | this doc §C | approved, build third |

Order rationale: B defines the EV data and ships the `Feed` field; A gives every feed its proper home (including the Live workspace shell with its offline state); C fills the Live workspace and reuses B's devig engine on a fast clock.

**Standing constraints (user-set, apply to all three):** free-only (public-endpoint scraping approved; read-only; fail-soft + pluggable everywhere; no paid feeds). Feeds are **fully separate** — no feed's numbers appear inside another feed's workspace; they meet only in the Ledger (feed-tagged rows) and Eval (per-feed panels). No automated bet placement, ever. Execution model for Live: the user's PC runs the engine during game hours.

**The three feeds:**
1. **Reasoning** (exists) — model board → blind skill → Builder. Untouched by this program.
2. **Market EV** — pure market math, no model/skill involvement.
3. **Live EV** — the same market math on a seconds clock plus GUMBO game state, alert-driven.

---

## §B — Feed 2: Market EV (summary; full spec in its own doc)

`edge/ev.py` (pure devig/consensus/join/edge) + `edge/ev_run_cli.py` + `ev.yml` every 30 min in the scan window, local-run fallback for IP blocks. Pluggable scrapers `edge/data/dk.py` / `edge/data/pinnacle.py` (parsers fixture-tested; endpoints verified empirically — DK 403'd locally in probing, Pinnacle guest is backup; UD open, PP CI-only). Publishes `ev/ev_board.json` + timestamped archive. Dashboard section: ranked market-edge table (exact-line matches only for headline edge; ≥ +3.0 pts highlighted), source-health chips, freshness stamp, own mini slip strip (2–6 legs, consensus-probability EV) posting with `Feed = market-ev`. New Bets field `Feed` (singleSelect `reasoning`/`market-ev`/`live-ev`, programmatic provisioning; Builder defaults `reasoning`). Evaluation: per-feed ledger ROI (50-slip graduation bar), retro feed-CLV from archives, head-to-head vs Feed 1 from archives.

---

## §A — Dashboard redesign

### A1. Information architecture

- **Left sidebar** (collapsible to icons), replacing the single tab row:
  - **REASONING** — the existing world, unchanged inside: Focus / Board / Builder sub-tabs.
  - **MARKET EV** — Feed 2's section (§B).
  - **LIVE** — Feed 3's workspace (§C); when the local engine isn't running (i.e., always on the deployed site), a clean "engine offline — start locally" state with the last session's summary.
  - divider —
  - **LEDGER** — existing ledger + new feed filter (All / reasoning / market-ev / live-ev); summary strip shows per-feed ROI side by side.
  - **EVAL** — existing Eval tab content plus the CLV tab folded in as a section (both answer "is it working?"); gains a per-feed dimension as feeds accumulate settled slips.
- **Top status bar** (thin, always visible): board freshness ("scanned 5:40 PM ET"), robot health dots, bankroll, today's P/L. Health dots derive from **data freshness, not the GitHub API**: scan = `board.json generated_at`; ev = `ev_board.json generated_at`; grade/clv/settle = most recent graded pick / scored pick / settled slip timestamps already available from the picks/bets APIs. Green within expected cadence, amber late, red stale >24h.
- **Mobile:** responsive collapse (sidebar → bottom icon bar); no separate mobile design.

### A2. Visual language

- Keep the established DNA: dark zinc, mono numerals, density over decoration, restrained pro-terminal. This is a **reorganization, not a re-theming** — existing components (PropTable, FeaturedProp, Ledger, Builder, panels) move house with at most cosmetic touch-ups.
- **Feed identity accents**, used ONLY for identity (sidebar active indicator, Ledger row tags, Eval panel headers): Reasoning = emerald, Market EV = blue, Live = amber. Semantic number colors (green positive / red negative) stay universal and are never repurposed for feed identity.
- Implementation note for the plan: the executor should apply the `frontend-ui-engineering` skill's discipline (production-quality layout/state polish) during this sub-project.

### A3. Component/technical shape

- `DashboardShell` refactors from a `View` string union to `{feed, subview}` navigation state; `ViewToggle` becomes `Sidebar` + per-feed sub-tab strips. URL hash (`#reasoning/board`, `#market`, `#live`, `#ledger`, `#eval`) so views are linkable and reload-stable.
- Status bar = new `StatusBar` component fed by a small `/api/health` route aggregating the freshness sources above (one Airtable read + two Blob metadata reads, cached ~60s).
- Existing tests keep passing (pure lib functions untouched); new tests: health-status derivation (fresh/late/stale boundaries), nav state ↔ hash round-trip.

### A4. Failure/empty states

Every workspace renders honestly when its data source is missing: Market EV → stale banner over last good list; Live → engine-offline state; Eval/CLV → small-sample and no-data captions (already exist). The status bar is the single place that says *why* something is stale.

---

## §C — Feed 3: Live EV

### C1. Engine — `edge/live_run_cli.py` (runs on the user's PC on game nights)

One command starts the night. Components, each isolated and fail-soft:

- **UD live poller** (~10s): the open `api.underdogfantasy.com` over/under endpoint, filtered to live/in-game entries (exact live-entry shape discovered empirically in implementation — probing confirmed the API is open; the live flagging is the unknown).
- **Book live poller** (~10–15s): the same pluggable scraper modules as Feed 2 (`dk.py` / `pinnacle.py`), hitting their live-prop endpoints. Same expectation: blocks are weather, chips go red, engine continues.
- **GUMBO tracker** (~10s per live game): `statsapi.mlb.com/api/v1.1/game/{gamePk}/feed/live` with `diffPatch` polling for efficiency — pitch count, current batter/pitcher, count, runners, and per-player pace toward tonight's lines ("7 Ks through 5 IP, line 8.5").
- **Devig + edge**: reuses `edge/ev.py` verbatim — same math, faster inputs. Live alert threshold defaults **+4.0 pts** (live holds are fatter and lines noisier than pregame; constant, tunable).
- **Alert lifecycle**: an alert opens when edge ≥ threshold with an exact line match, carries its GUMBO context line, updates in place as prices move, and expires the moment the edge closes or the line moves — expired alerts are kept in the night's archive, never shown as live.
- **Storage**: append-only local SQLite (`live/YYYY-MM-DD.db`): every poll snapshot, every alert open/close, every game-state tick. This is the evaluation record — live-feed CLV and alert hit rates are computable from night one, for every alert, bet or not.

### C2. Surface — the Live workspace (local only)

- Runs when the dashboard runs locally next to the engine (`next dev`/`next start`); a file-reading API route (`/api/live`, enabled only when the local live DB exists) serves the workspace. The deployed Vercel site always shows the offline state — no cloud component, no Blob writes on a seconds clock.
- Three stacked zones: **Alerts** (newest first: player · prop · UD live line · consensus % · edge pts · age in seconds · context line), **Game boards** (per-live-game pace panels from GUMBO), **Log strip** (per-source health, poll latency, alert count).
- Optional **browser notification** toggle for new alerts (no sound v1).
- **Execution is manual** — the user's thumb in the UD app. A one-tap "logged it" button on an alert records the bet to the Bets table with `Feed = live-ev` (single API call; slips assembled in the UD app, logged flat here).
- **Season note:** MLB is the proving ground now; the engine is sport-agnostic where possible so NBA live (the volume market, from late October) is a source-module addition, not a rebuild.

### C3. Honest expectations (recorded so future-us remembers)

Live pick'em edges come from **cross-platform lag** (UD live lines trailing sharp books), not from beating official data feeds. Alert windows are seconds-to-minutes; platforms throttle and limit consistent live winners; live hold is fatter than pregame. The feed's job is to make ~15 seconds of human decision time information-rich, and to *measure honestly* (via the SQLite archives) whether this edge exists at our latency before any conclusions are drawn. The 50-settled-slips graduation bar applies to `live-ev` like every other feed.

---

## Shared foundations (built once, in B)

- `Feed` attribution field on Bets + Ledger feed filter + per-feed `summarizeLedger`.
- Devig/consensus/edge math in `edge/ev.py` (B builds, C reuses).
- Pluggable book scrapers in `edge/data/` (B builds, C adds live endpoints to the same modules).
- Archive-everything discipline: `ev/archive/*` (B), `live/*.db` (C), `lines/*` (exists) — evaluation is always retroactively possible.

## Tooling notes

- **Firecrawl (github.com/firecrawl/firecrawl): evaluated, not adopted for odds.** Our odds sources are JSON APIs — direct requests are faster and exact; where blocked, the block is IP/fingerprint-level, which self-hosted Firecrawl doesn't circumvent (its anti-bot strength is in the paid cloud, which violates free-only). **Revisit when building the deferred umpire/injury-news ingestors** — messy-HTML-to-structured-data is exactly its shape, self-hosted is free, and Playwright (already available) is the simpler alternative to weigh it against.

## Parking lot (explicitly deferred, so nothing is forgotten)

Umpire + injury-news ingestors (Firecrawl/Playwright candidates) · BetOnline + Bookmaker/CRIS scraper modules (sharp offshore books; heavy bot protection — attempt after the DK/Pinnacle/FanDuel pipeline proves out) · consensus book-weighting (Pinnacle > FanDuel > DK; needs source-health data first) · Apps-Script 1-min pregame cadence upgrade (if CLV data shows closing-timing matters) · PP local access workaround for live · NBA live source modules (late October) · paid odds feed reconsideration (only if `market-ev`/`live-ev` ROI proves it) · weather into the projector · `Model Mu` backfill · bankroll auto-derived from ledger · vision/watching experiments (toy, not edge).

## Testing (program level)

Each sub-project keeps the house standard: pure math fixture-tested (devig, edge, alert lifecycle, health derivation), parsers on fixtures, thin fetchers smoke-tested live, UI states (fresh/stale/offline/empty) unit-tested where logic exists, and a manual acceptance night per feed. Evaluation gates: no conclusions on any feed before 50 settled slips; live feed additionally requires its SQLite archives to confirm alert edges were real (line actually available at alert time) before scaling stakes.
