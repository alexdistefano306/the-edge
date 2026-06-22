# The Edge — Cloud Dashboard & Data Enrichment (Design Spec)

- **Date:** 2026-06-22
- **Author:** Alex (with Claude)
- **Status:** Draft for review
- **Builds on:** `docs/superpowers/specs/2026-06-21-the-edge-mlb-accuracy-design.md`, `the-edge-SKILL-v3.0.md`
- **Touches:** `edge/scan.py`, `edge/pipeline.py`, `edge/packet.py`, `edge/projection/*`, `edge/data/*`; adds a Next.js dashboard, a GitHub Actions scan workflow, and Vercel Blob storage.

---

## 1. Problem & Context

The front half of The Edge works on live data: `python -m edge.scan` sources tonight's props (PrizePicks + Underdog), pulls verified MLB StatsAPI stats, projects the modelable props, and writes a ranked `focus_set.json`. But everything after that is blind and manual — the only way to *see* tonight's board, what the model rated, and what data fed those ratings is to read raw JSON in a terminal. There is no way to review the slate, inspect a projection's inputs, or hand the shortlist to the v3.0 skill without manual file juggling.

This build adds the missing surface: a **cloud dashboard** that shows the board, the model's ratings, and the inputs behind them, with a one-click export to the reasoning skill — and, because a dashboard is only as good as the data behind it, a **data-enrichment pass** that surfaces far more of what the model already fetches and adds the opponent/conditions context that is the system's next accuracy lever.

**User's north star (unchanged):** the most accurate **reasoning-first** prediction model possible. It is *not* an EV/value model — market data is at most a yardstick, never the driver. (See §2 Non-Goals; this constraint shapes the market-data decision in §5.5.)

---

## 2. Goals & Non-Goals

### Goals
- **See the slate.** A professional dashboard showing the full sourced board (~1,478 props) and the ranked focus set, viewable from any device including phone.
- **See the rating and why.** For each projected prop, show the model's projection + confidence and, on drill-down, the exact inputs that produced it (recent form, splits, opponent, conditions) — and surface *where data was missing*.
- **Export to the skill in one click.** Produce the blind reasoning list (lines withheld) that gets pasted into `the-edge-SKILL-v3.0`.
- **Run unattended in the cloud.** Scan nightly and on-demand with **zero computer involvement**.
- **Go big on data.** Surface the richness already in the fetched game log, build the performance-vs-line view, add opponent-aware context and game conditions, and grow a line-history archive.

### Non-Goals (explicitly parked)
- **Auto-reasoning / auto-logging.** The skill step stays manual; the user reviews picks before logging while the model is still earning its graduation. (Future phase.)
- **Live betting-market data** — cross-book odds, "sharp %," EV+ plays, intraday line movement. Contradicts reasoning-first; needs a paid odds feed; marginal benefit. **Cut.** (The *line* itself is kept as a reference — see §5.5.)
- **Payout/promo optimizer.** Still parked.
- **NBA/NHL.** MLB first.

---

## 3. Architecture

Three cooperating pieces. The scan runs where it already works conceptually — on a cloud runner with no time limit and native Python — and publishes a single data file the dashboard reads.

```
┌─ GITHUB ACTIONS (cloud scan) ───────────┐        ┌─ VERCEL (dashboard) ──────────────┐
│  nightly cron  +  manual dispatch        │        │  Next.js + TypeScript + Tailwind  │
│    python -m edge.scan --publish         │        │  • Board view (all ~1,478)        │
│      • source PP + UD (direct, or via    │        │  • Focus view (ranked)            │
│        BrightData proxy if blocked)      │        │  • Drill-down: inputs + charts    │
│      • project + enrich                  │        │  • Export (blind list)            │
│      • write board.json + archive line   │        │                                   │
│      • upload to Vercel Blob ────────────┼──Blob──▶│  reads board.json, renders        │
│                                          │        │  "Scan" button ─dispatch─▶ GH API │
└──────────────────────────────────────────┘        └────────────────────────────────────┘
```

- **Dashboard:** Next.js (App Router) + TypeScript + Tailwind on Vercel. Dark, dense, professional "analyst terminal" aesthetic (toned down from the concept — no neon/glow; muted accent, grounded palette). Reads `board.json` from Vercel Blob.
- **Cloud scan:** a GitHub Actions workflow runs `edge.scan --publish` on a nightly cron and via `workflow_dispatch` (the dashboard's **Scan** button calls the GitHub REST API to dispatch it). No 60s serverless limit; native Python; free for personal use.
- **Storage:** **Vercel Blob** holds `board.json` (current slate) and a dated archive (`archive/board-YYYY-MM-DD.json`) for line history. One integration, no database.
- **Phase-0 spike:** before committing the cloud-fetch path, run one scan on a GitHub runner to learn whether PP/UD block datacenter IPs. Pass → done. Fail → route board fetches through **BrightData** residential proxy and re-test. (The TLS failures in prior notes were the Claude *sandbox's* intercepting proxy, a different cause — Vercel/GitHub may simply work.)

**Why not run the scan inside a Vercel function:** the projection loop makes many sequential MLB StatsAPI calls (multiple minutes), exceeding Vercel's 60–300s function limit. GitHub Actions has no such limit and runs the existing Python nearly as-is.

---

## 4. Data Contract — `board.json`

The scan emits **one file the dashboard reads** — every sourced prop, each annotated. Rated props carry rich `inputs`/`recent_form`/`splits`/`opponent_context`/`conditions`; un-rated props carry a `skip_reason`. The contract reserves slots for fields that populate in later phases (opponent, conditions, line history) so the UI can be built once and light up as the data arrives.

```jsonc
{
  "schema_version": 2,
  "generated_at": "2026-06-22T23:25:00Z",
  "season": 2026,
  "slate": { "games": 52, "first_pitch_earliest": "2026-06-22T22:05:00Z" },
  "source_counts": { "prizepicks": 227, "underdog": 1251, "merged_deduped": 1478 },
  "props": [
    {
      "id": "aaron-judge-hits-1.5-underdog",
      "player": "Aaron Judge", "player_id": 592450, "team": "NYY", "position": "OF",
      "opponent": "BOS", "venue": "Fenway Park", "game_time": "2026-06-22T23:10:00Z",
      "prop_type": "Hits", "line": 1.5, "book": "Underdog",
      "projectable": true, "in_focus": true, "rank": 1, "prerank_score": 0.83,
      "projection": { "mu": 1.84, "prob_over": 0.82, "variance_class": "stable", "lean": "OVER" },
      "inputs": {                                  // what fed the projection
        "model": "hitter_per_pa", "season": 2026,
        "per_pa_rate": 0.31, "expected_pa": 4.2, "park_factor": 1.0, "games_sampled": 14
      },
      "recent_form": {                             // free: derived from the gamelog we already fetch
        "stat": "Hits",
        "games": [ { "date": "2026-06-20", "opp": "@BOS", "value": 3, "over": true } /* …up to 15 */ ],
        "over_rate_vs_current_line": 0.73, "over_count": 11, "sample": 15,
        "l5_avg": 2.2, "l15_avg": 1.9, "season_avg": 0.392, "trend": "up"
      },
      "splits": {                                  // free: from the gamelog
        "vs_rhp": { "pa": 212, "rate": 0.302, "over_pct": 0.68 },
        "vs_lhp": { "pa": 98,  "rate": 0.324, "over_pct": 0.72 },
        "home":   { "rate": 0.318, "over_pct": 0.74 },
        "away":   { "rate": 0.289, "over_pct": 0.63 }
      },
      "opponent_context": {                        // Phase D (new data): opposing starter + bullpen
        "opp_starter": "Nick Pivetta", "opp_starter_hand": "R",
        "opp_starter_stats": { "era": 4.36, "xera": 4.12, "k_pct": 0.189, "bb_pct": 0.082, "whip": 1.38 },
        "bullpen": { "era": 3.78, "k_pct": 0.231, "rank": 18 }
      },
      "conditions": {                              // Phase D (new data): weather + park
        "park_factor": 1.0,
        "weather": { "temp_f": 64, "wind_mph": 11, "wind_dir": "out_to_rf", "precip_pct": 15, "humidity": 68 }
      },
      "line_history": [                            // grows from the nightly archive; sparse at first
        { "date": "2026-06-20", "line": 1.5, "result": 3, "over": true }
      ],
      "data_gaps": [],
      "skip_reason": null
    },
    {
      "id": "some-hitter-hits-0.5-prizepicks",
      "player": "Some Hitter", "prop_type": "Hits", "line": 0.5, "book": "PrizePicks",
      "projectable": false, "in_focus": false,
      "projection": null, "inputs": null,
      "skip_reason": "player_id_unresolved"
    }
  ]
}
```

- `focus_set.json` is still emitted (= the `in_focus` props) for back-compat with the current skill handoff; the dashboard's export supersedes it.
- **Archive:** each scan also writes `archive/board-YYYY-MM-DD.json` to Blob (full slate, lines only). At scan time, `line_history` for each prop is assembled by reading the archive for prior (player, prop_type) entries and joining the realized result. Starts empty; compounds nightly. Methodology-safe: it's the system's *own* recorded data used as a reference/backtest, never a pick driver.

`skip_reason` → human strings: `player_id_unresolved` → "Couldn't match this player in MLB StatsAPI"; `no_projector` → "No model for this prop type yet"; `insufficient_history` → "Not enough game history to project"; `not_projectable` → "Not modeled — sourced for grading only".

---

## 5. Data Enrichment ("go big")

### 5.1 Surface the game log we already fetch (free)
`scan` currently fetches each player's full season game log and keeps only a season-average rate. Retain the per-game series and derive: `recent_form.games` (last 15), L5/L15 averages, season average, and a simple trend. No new data source.

### 5.2 Splits (free)
From the same game log, compute home/away and (where the log carries opponent-hand) vs-RHP/vs-LHP rates and over-percentages.

### 5.3 Performance vs the line (free)
Overlay tonight's `line` on the recent-form series → `over_rate_vs_current_line` and per-game over/under flags. This is the dashboard's centerpiece chart and a genuine model sanity-check.

### 5.4 Opponent-aware context + conditions (new data — the accuracy lever)
- **Opponent:** opposing probable starter + handedness + rate stats (ERA/xERA/K%/BB%/WHIP), and team bullpen rates/rank — from MLB StatsAPI (probable pitchers + team stats).
- **Conditions:** park factor (already have) + game weather (temp, wind speed/direction, precip, humidity) from a free weather source keyed on venue. Wind/temperature materially affect totals-type props.
- These feed both a richer reasoning packet and the dashboard's opponent/conditions panels. They are the **highest-effort** part and are sequenced last (§7) so the dashboard ships first.

### 5.5 The line as a reference — and calibration (decision)
We **keep the line everywhere as a reference/scoreboard** (in the table, on the chart, in history) but **never as a pick driver**. We build the performance-vs-line view (5.3, free now) and the self-growing line-history archive (§4, free over time). We **cut** all live-market/EV data (odds, sharp%, EV+, intraday movement).

Bonus: comparing the model's projection to where the line sits, and tracking over-rate vs the line, *is* calibration — directly serving the graduation bar (beats baseline; confidence calibrated within ±7%). A `Baseline Lean` at pick time (already flagged in the prior spec) plus this line history make the model's edge provable.

---

## 6. The Dashboard

### 6.1 Aesthetic
Dark, dense, professional **analyst terminal** — the PROP EDGE concept, toned down: grounded palette, one muted accent, normal type weights, hairline borders (no glow/neon/laser lines). Information-forward. Monospaced numerals for figures.

### 6.2 Views
- **Header:** wordmark, scan timestamp + slate summary (games / props sourced / in focus), **Scan** and **Export** buttons, auto-refresh indicator.
- **Focus** (default): the ranked shortlist — the props you act on.
- **Board:** all ~1,478, with filters (book · prop type · team · player search · "rated only") and sort (rank / P(over)).
- **Prop row:** rank, player, matchup, prop, line, L5, and a **diverging confidence meter** (centered at .50, right = OVER, left = UNDER, length = conviction) + lean label + P(over). Un-rated rows are muted with their `skip_reason`.

### 6.3 Drill-down (the "what the model saw" panel)
For the selected prop:
- **Projection summary:** μ, P(over), variance, lean.
- **Performance-vs-line chart:** last 15 games' actual stat vs the line, with over-rate (e.g. "73%, 11 of 15").
- **Inputs:** the exact model inputs (per-PA rate / K% / expected PA or IP, park factor, games sampled, season).
- **Splits:** vs L/R, home/away.
- **Opponent & conditions:** opposing starter + bullpen, weather (Phase D).
- **Line history:** prior lines for this player+stat and how they performed (grows over time).
- **Data gaps:** any input the model lacked, surfaced explicitly.

### 6.4 Export
Default selection = focus set. **Withholds the line** (preserves the Step-0 blind methodology — non-negotiable), with an explicit off-by-default "include lines" toggle that warns the skill will no longer reason blind. Output: copy-to-clipboard JSON (the `reasoning_view` array the skill reads) + downloadable file. Toast: "Copied 15 props to clipboard · lines withheld".

### 6.5 Lexicon & states (UX copy)
Consistent terms everywhere: **board** (full set), **focus** (shortlist), **rating** (model output), **lean** (direction), **book** (PP/UD), **scan** (the pull), **export** (handoff), **prop** (becomes a **pick** only once logged). Failures are **loud and specific** ("Scan failed — Underdog didn't respond. The board wasn't changed.") per the no-silent-failures ethos. Empty states are diagnostic ("Nothing made the focus list. Props were sourced but none could be projected — open Board to see why.").

---

## 7. Phased Build Order

Each phase ships something usable; the data contract (§4) is defined once, up front, so the dashboard is built against the full shape and lights up as data arrives.

- **Phase A — Data contract + scan emits `board.json`.** Keep un-projectable props (with `skip_reason`); capture projection `inputs`; surface game-log richness (recent form, splits, performance-vs-line — §5.1–5.3). Manual `--publish` to Blob. *Ships: real, rich data file.*
- **Phase B — Dashboard v1 on Vercel.** Board + Focus views, confidence meter, drill-down (everything except opponent/conditions, which render as "—/gap" until Phase D), export, filters. Reads Blob. *Ships: the thing the user looks at, from phone.*
- **Phase C — Cloud scan.** GitHub Actions workflow (nightly cron + `workflow_dispatch`); Scan button dispatches via GitHub API; publish to Blob; nightly archive for line history. Phase-0 spike; BrightData fallback if blocked. *Ships: hands-off, no computer.*
- **Phase D — Opponent + conditions.** Opposing starter + bullpen + weather (§5.4) into `board.json`; dashboard's opponent/conditions panels light up. *Ships: the accuracy lever.*

---

## 8. Non-Functional / Constraints
- **Pure-Python** for `edge/` (no numpy/scipy); GitHub runner uses its own Python — fine, the code is stdlib-only. Concurrency for the projection loop is allowed via `concurrent.futures` (stdlib) if needed.
- **No silent failures.** Boards/grading/scan fail loudly; the dashboard shows a specific failure banner and never overwrites the last good board on a failed scan.
- **Secrets:** Vercel Blob token, GitHub PAT (for dispatch), AIRTABLE_API_KEY, optional BrightData creds — stored as Vercel/GitHub secrets, never committed.
- **Repo on GitHub** required for Actions (one-time push).
- **Methodology guardrail:** the export withholds lines; market data is reference-only.

---

## 9. Open Questions / Risks
- **IP blocking (settled by the Phase-0 spike).** If PP/UD block datacenter IPs, route through BrightData; small added cost/config.
- **Weather source.** Pick a free, key-light source keyed on venue lat/long; degrade gracefully (data gap) when unavailable.
- **Probable-pitcher availability.** Early-evening scans may run before lineups/probables are confirmed → opponent context is a `data_gap` for those props, surfaced as such.
- **Line-history latency.** Empty until the nightly archive accumulates (~2 weeks for a useful sample).

---

## 10. Out of Scope (this build)
- Auto-reasoning / auto-logging via Claude API (future).
- Live odds / EV / sharp-money data.
- Payout/promo optimization; NBA/NHL; subscription product.
