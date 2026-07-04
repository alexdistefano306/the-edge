# The Edge — Matchup Ingestors (Sub-project 2: analysis, not research) — Design

*2026-07-03 · brainstormed and approved in-session · follows the learning-loop build (spec 2026-07-02-the-edge-learning-loop-design.md)*

## Goal

Put the data behind the Key-Factor tags into the nightly packet, so the blind skill **analyzes** pre-assembled matchup facts instead of researching them mid-reasoning. Four ingestors ship (platoon, lineup-spot, rest-workload, bullpen); two are deferred honestly (umpire, injury-news — no reliable free pre-game source; the skill keeps self-sourcing them and records DATA GAPS). Principle from the design discussion: **ingest everything obtainable for the skill to weigh; only statistically grounded effects enter the numeric model.**

## Part 1 — Four ingestors (scan-side)

All live as cached, fail-soft fetchers in `edge/data/mlb.py` + wiring in `edge/scan.py`'s enricher — a miss records a `data_gaps` entry and leaves the model neutral, never breaks the run (existing pattern). All results attach to the board entry as a new `matchup` block (sibling of `opponent_context`/`conditions`) and flow into the blind export + `focus_set.json` through the existing packet builders. Everything in the block is line-free by construction — no blind-integrity risk.

| Ingestor | Source (MLB StatsAPI, already integrated) | Cost/run | Packet content |
|---|---|---|---|
| **Platoon** | Hitter season splits vs LHP/RHP (`statSplits`, sitCodes `vl`/`vr`), cached per player; opposing starter's `pitchHand` via person lookup, cached (~30/day). Pitchers: K% vs LHB/RHB (same sitCodes, pitching group) + opposing lineup handedness mix once lineups post. | 1 call/hitter + 1/starter | Hitter: `{opp_starter_hand, vs_hand: {pa, rate}, overall: {pa, rate}}` (per the prop's stat). Pitcher: `{k_pct_vs_lhb, k_pct_vs_rhb, opp_lineup_hand_mix: {L, R, S} \| null}` |
| **Lineup slot** | Game live feed / boxscore `battingOrder` once lineups post (~1–4 h pre-game; evening scans catch it), 1 call/game (~15), cached | ~15 calls | `{slot: 1-9, posted: true}` or `{slot: null, posted: false}` + gap `lineup_unposted` |
| **Rest / workload** | Derived from gamelogs already fetched — zero new calls. Pitcher: days since last start, last-outing pitch count. Hitter: games played in last 7 days. | 0 | `{days_rest, last_pitch_count}` (pitcher) / `{games_last_7}` (hitter) |
| **Bullpen** | Opposing team reliever aggregate (K%, ERA) from roster relievers, cached per team per run; own starter's `avg_ip_starts` (already computed) as "when the pen arrives" | ~2 calls/team, ≤30 teams, cached | `{opp_bullpen: {k_pct, era, sample_ip}, starter_expected_ip}` |

## Part 2 — Model integration (statistically grounded only)

- **Platoon (hitter props):** effective per-PA rate = the vs-hand split shrunk toward the hitter's overall rate by split sample size, using the existing `shrink()` machinery (`edge/projection/context.py`), then through the existing opponent/park factors. The applied platoon factor is exposed in `inputs` so the skill sees what's already priced in (the skill doc's double-counting warning covers this).
- **Expected PA by lineup slot (hitter props):** replaces the hardcoded 4.3 when posted — table (slot → expected PA): 1→4.7, 2→4.6, 3→4.5, 4→4.4, 5→4.3, 6→4.2, 7→4.0, 8→3.9, 9→3.7; unposted → 4.3 + `lineup_unposted` gap. `expected_pa` and its source (`lineup_slot` / `default`) recorded in `inputs`.
- **Rest/workload and bullpen: packet-only** — qualitative context for the skill; no formula until the Eval tab's tag slices show the effect is real and worth modeling.
- Ranking safety: the audit build's clamp + variance-weight ranking guards already bound how much any new-input noise can move the focus set.

## Part 3 — Skill v3.2, Eval filter, plumbing

- **Skill v3.2** (same filename `the-edge-SKILL-v3.0.md`, internal version fields bump; rebuild bundle with Python zipfile; user uploads + confirms the v3.2 banner — the one manual step): the reasoning steps gain a **Matchup** subsection consuming the new block (platoon/lineup/rest/bullpen are now analysis, not research); sample packet updated with the `matchup` block; `umpire` and `injury-news` tags annotated "self-sourced — record a DATA GAP when unknown"; `Model Version = "v3.2"` (correctly resets the Eval review cohort, since inputs changed).
- **Eval v3-filter rider:** `summarizeEval` and the Eval tab count only picks whose `Model Version` starts with `v3` — the 38 pre-v3 April rows (v2.0/v2.1, mixed sports, no provenance fields) remain as history but no longer pollute calibration, completeness, or slices. The recent-picks table in the Eval tab shows v3+ only, matching the summary.
- **No new workflows** — everything rides the existing hourly scan. Snapshot size guard: the `matchup` block is board-only; `scripts/publish-blob.mjs` snapshots stay slim (id/player/prop/line/book/lean/prob_over + the learning-loop's focus-prop mu/inputs enrichment) — CLV and backfill are unaffected.

## Error handling

| Case | Behavior |
|---|---|
| Any ingestor fetch fails / times out | That prop gets a `data_gaps` entry (`platoon`, `lineup_unposted`, `bullpen`, `workload`); factors stay neutral; run continues |
| Lineups not yet posted (early scans) | `matchup.lineup.posted=false`, expected PA falls back to 4.3; the evening scans (30-min cadence) fill it for the slate that matters |
| Split sample tiny (e.g. 12 PA vs LHP) | `shrink()` regresses it toward the overall rate — tiny samples barely move the number; raw + shrunk both in `inputs` |
| Opposing starter unannounced | Platoon uses overall rate + gap `starter_unconfirmed` (existing gap name, reused) |
| Old v2.x picks | Excluded from Eval math by the v3 filter; untouched in Airtable |

## Testing

- **Python (pytest, fixtures — existing `tests/data` pattern):** platoon shrink arithmetic (exact numbers); expected-PA table lookup + unposted fallback; rest/workload derivation from gamelog fixtures; bullpen aggregation; enricher fail-soft (fetcher raising → gap recorded, projection still produced); packet builders carry `matchup` and remain line-free (extend the existing blind-export leak tests).
- **TypeScript (Vitest):** `summarizeEval` v3 filter with mixed v2/v3 fixtures (v2 rows excluded from every section, including the review banner's cohort); board type gains the optional `matchup` field without breaking existing components.
- **Manual acceptance:** one evening scan shows focus props carrying platoon/lineup/rest/bullpen in the dashboard export; a pick made that night shows the skill's Matchup step citing packet data instead of searching; Eval tab shows only v3+ counts.

## Out of scope

Umpire + injury-news ingestors (scraping-dependent; revisit if Eval shows those tags carry signal). Modeling rest/bullpen numerically. Multi-sport (NBA/NHL) ingestors. Dashboard redesign (sub-project 3, next). Weather-in-projector (weather is already ingested + displayed; modeling it stays deferred with the same "earn it via Eval" bar).
