# The Edge — Tennis Projection Model (ATP + WTA) — Design Spec

**Date:** 2026-07-14
**Slice:** Tennis — the 4th per-sport projection vertical (after WNBA, LoL, CS2), under the approved multi-sport program (spec 2 skill v3.x + spec 3 per-sport algorithmic models).
**Status:** design (feeds the implementation plan). Recon complete (`scratchpad/tennis-recon.md`, 2026-07-14, Opus, read-only + web cross-checked).
**Execution model:** Fable 5 reasoning/advisor (main loop); Opus 4.8 + Sonnet 5 subagents technically execute, one task per fresh subagent, reviewed + committed between; reversible branch→PR→merge. TDD throughout; MLB + WNBA + LoL + CS2 + Feed-2 goldens stay green as invariants.

**Legend:** **[CONFIRMED]** verified in-repo or on ≥2 web sources. **[PROVISIONAL]** tour-average / community estimate, recompute from the data pull. **[GATE]** a hard verification gate — no live pricing on that family until it passes.

---

## 1. Goal

Price the live Underdog + PrizePicks tennis player props from a **single hierarchical point-process simulation** of the match, so that every count prop (games, sets, aces, double faults, break points, fantasy score) is read off **one mutually-consistent, correctly-shaped (bimodal) joint distribution** — which the per-stat unimodal book pricing handles crudely. ATP and WTA are modeled and calibrated **separately**. The edge is the joint sim + retirement-void asymmetry, **not** out-guessing the (efficient, liquid) ace line.

Feed-2 (Market EV) tennis is already live (`leagues.tennis.enabled=True`) and is untouched by this slice. This slice adds **Feed-1** (the reasoning-board projection) tennis.

---

## 2. Architecture (why a NEW engine, and the pieces)

Tennis **cannot** reuse the existing distribution engines:

- `count.prob_over` → `lines._count_survival` is **Poisson (c≤1) / NB (c>1)** — both **unimodal**. Tennis **Total Games** is **bimodal** (a 2-set cluster and a 3-set cluster with a trough between); a single NB/Normal misprices the trough. **[CONFIRMED, research §2e / Barnett-Clarke]**
- `binom.prob_over` is exact Binomial for an **under-dispersed single partition** (LoL assists). Aces are *conditionally* Binomial(service-points, ace-rate) but the **dominant** dispersion driver is **variable match length** (service points 60–140+), so **marginally aces are over-dispersed** — Binomial(fixed n) is the wrong marginal. **[CONFIRMED]**
- Every prop is downstream of **one correlated point process** (aces correlate with games played; games with sets), so they must come off **one** simulation to stay consistent; independent per-stat sums understate variance (esp. Fantasy Score). **[CONFIRMED]**

Closest existing analogue is `cs2_rounds.expected_rounds` (model a volume the book doesn't price, feed a count model) — but tennis needs the **full hierarchical chain**, not a lookup table.

**Pieces (each a file, in dependency order):**

1. `edge/projection/tennis_markov.py` — **pure** hierarchical engine: game-hold `G(p)`, tiebreak DP, set (O'Malley iteration / small exact DP), match assembly (reuse the Bo3/Bo5 polynomials that already live in `edge/devig_series.py`). No I/O. **HARD GATE #1 (G(p) hold calibration) lives here.**
2. `edge/projection/tennis_sim.py` — **pure, seeded** Monte-Carlo of the same point process + closed-form sets/match. One `simulate_match(...)` returns a per-replicate record; `prob_over(line, family)` reads the empirical distribution. Deterministic (fixed seed, like `combo.py`).
3. `edge/projection/tennis.py` + `edge/projection/tennis_context.py` — model core: ATP/WTA-separate serve/return priors, Efron-Morris (James-Stein) shrinkage, surface weighting, Barnett-Clarke opponent combine, **Elo / devigged-moneyline anchor** (re-centers the two `p` so the sim's match-win matches the market — point models alone are the *worst* raw match-outcome predictors, Kovalchik 2016), clamps, fail-soft `data_gaps`. Implements `classify/project/projectable/stat_key` (the `registry.Projector` interface).
4. `edge/data/tennis.py` — Sackmann-mirror parser (priors + rolling serve/return rates), ESPN-scoreboard parser (schedule + same-day games/sets grading), tennis-data.co.uk parser (odds/backtest), opponent resolution + surface tagging, grading resolution. Pure parsers unit-tested on fixtures; **live fetch LOCAL-ONLY** (residential-IP, the `data/lol.py` / `dk_browser` precedent). Disk cache + fail-soft.
5. Wiring — `PROJECTORS['tennis']`, `intake.VARIANCE['tennis']`, extend `lines.DISPERSION['tennis']`, `calib.REALIZED['tennis']`, `scan._enricher_for` tennis branch (`make_tennis_enricher`), missing `sources.py` aliases, `grade_run_cli` ESPN dispatch.
6. Skill layer — `### Tennis` (with ATP/WTA notes) under SPORT-SPECIFIC REASONING NOTES; rebuild + human re-upload the `.skill`.

---

## 3. The engine (T1: `tennis_markov.py`) — the confirmed math

### 3.1 Game-hold `G(p)` **[CONFIRMED this session, evaluated directly]**

For server point-win prob `p` (standard 15/30/40/deuce scoring):

```
G(p) = p^4
     + 4·p^4·(1−p)
     + 10·p^4·(1−p)^2
     + [ p^2 / (1 − 2p(1−p)) ] · 20·p^3·(1−p)^3
```

The deuce factor `p^2/(1−2p(1−p)) ≡ p^2/(p^2+(1−p)^2)` (win-2-in-a-row-else-reset). Sanity (must be unit-tested, values verified on the interpreter by the red-team): `G(0.64)=0.8126`, `G(0.57)=0.6700`, `G(0.59)=0.7145`, `G(0.5)=0.5`, strictly increasing on (0,1). Top-50 point-win band 0.60–0.70 → hold 73.6%–90.0%.

**Point-level vs tour-mean hold (matters for GATE #1):** `G(0.64)=81.3%` is the hold at the *point* level for a single p; the observed **~80% ATP tour hold is a Jensen average** over the tour's spread of per-match p, not `G` at the mean p. Because `G` is convex in the operating band, `G(mean p) > mean(G(p))` (measured gap ≈ +1.07 pts ATP, +0.74 WTA). So do not calibrate against `G(p̄)` — see §3.3.

### 3.2 Tiebreak, set, match

- **Tiebreak** — exact DP over point scores with **alternating server** per the 1-2-2 rotation (each point uses `pA_serve` or `pB_serve`); to **7** (win by 2), and a **10-point** variant for slam final-set TBs (since 2022). A win-by-2 tiebreak is **unbounded past 6-6** (7-7, 8-8, …) — a naive point-score recursion overflows the stack (the red-team hit `RecursionError`). **Fold the ≥ n-n level into the two-point-block deuce closed form** `P(win from level) = pA(1−pB) / (pA(1−pB) + (1−pA)pB)` (win-both-else-reset over the 2-point serve block), where `pA`/`pB` are the two players' serve-point-win. The DP runs only over the bounded pre-deuce states.
- **Set** — Markov chain over game scores to 6 (win by 2), TB at 6-6. A holds their serve games with prob `G(pA_serve)` and breaks B's with `1 − G(pB_serve)`. O'Malley closed-form iteration or a small exact DP over the ~O(50) reachable game states. Returns `s` = P(A wins set).
- **Match** — reuse `devig_series` polynomials with `s` (set-win, not map-win): **Bo3** `P = s²(3−2s)`, **Bo5** `P = s³(6s²−15s+10)`. Super-tiebreak final set = a format flag replacing the deciding set with a 10-point TB.

**Set-independence is PROVEN, not assumed (red-team result):** a full alternating-serve set DP shows the set-win probability is **exactly independent of who serves first** (diff 0.00000 across matchups), so sets ARE identically distributed and the Bo3/Bo5 polynomial reuse is exact (matches an alternating-serve MC to ~7e-4 MC noise). The *only* residual bias is genuine physiological momentum (a deliberate modeling omission, not a math error); the **Monte-Carlo** (T2) can carry it if ever wanted by sharing the two `p` across sets.

### 3.3 [GATE #1] `G(p)` empirical-hold calibration — compute G PER-MATCH, then average (Jensen-corrected)

Before **any** games/sets prop prices live: from the Sackmann mirror compute **each match's** realized serve-point-win `pᵢ = (w_1stWon+w_2ndWon)/w_svpt` and its realized hold `holdᵢ`, then confirm **`mean(G(pᵢ)) ≈ mean(holdᵢ)`** per tour/surface within ~1.5 pts. **Do NOT check `G(p̄) ≈ hold̄`** — `G` is convex, so `G(mean p) > mean(G(p))` by ≈ +1.07 pts (ATP) / +0.74 pts (WTA), which would consume most of the tolerance as a pure convexity artifact and pass/fail spuriously. Production computes hold per-match from per-match p, so the per-match-then-average form is the meaningful, unbiased check. If it fails after the real pull, the point-win inputs or the combine are miscalibrated — do not go live. Tennis analogue of LoL's dispersion gate.

---

## 4. Prop-distribution layer (T2: `tennis_sim.py`)

One seeded simulator `simulate_match(pA_serve, pB_serve, best_of, ace_rate_A, df_rate_A, ace_rate_B, df_rate_B, surface, seed, n)` runs the point process `n` times and returns per-replicate records `{games_A, games_B, sets_A, sets_B, svpts_A, svpts_B, aces_A, dfs_A, bp_won_A, tiebreaks_A, service_games_lost_A, ...}`. `prob_over(line, family)` = empirical P(stat > line) with the standard half-integer / push handling the other projectors use.

| Prop family | Method | Why |
|---|---|---|
| Sets Won, Total Sets, match win | **closed-form** | tiny discrete support; exact from `s` + Bo3/Bo5 polynomials |
| Total Games, Games Won | **Monte-Carlo** | bimodal over set counts; MC over the point engine gives the exact joint |
| Aces, Double Faults | **Monte-Carlo** | rate × **simulated** service-point count; dominant dispersion is match-length variance the MC produces natively |
| Break Points Won, Service Games Lost, Tiebreaks Won | **Monte-Carlo** (read off sim) | keeps them correlated with games/sets |
| Fantasy Score (PP) | **Monte-Carlo** (score PP formula per replicate) | multimodal by set outcome; components correlated |

Deterministic seed (like `combo.py`) so tests are stable. **Bimodality assertion** is a required test (Total Games has two modes for a competitive Bo3).

### 4.1 [M4] Simulate ONCE per match, not once per prop — the enricher owns the sim

`registry.project(prop, stats)` runs once **per prop**, and the LoL/CS2 precedent runs all math inside `project`. If tennis ran `simulate_match` inside each `project` it would (a) re-run the full MC O(props) times per match (~8–16 props × 2 players) and (b) **break the §1 "one mutually-consistent joint" guarantee**: player B's props assemble `stats` with B as subject, and `simulate_match(pB, pA, …)` under a fixed seed produces *different* draws than A's call — so A's `games_A` and B's `games_B` won't reconcile against the same `Total Games`. **Mandate:** `make_tennis_enricher` runs `simulate_match` **exactly once per match**, with a **canonical player order** (sort the two names) and a **seed derived from the match key**, caches the per-replicate array keyed by match, and hands that distribution into `stats`. `project()` reads `prob_over(line, family)` off the passed distribution and **does not re-simulate**. This is the one place tennis's `project` contract differs from LoL/CS2 (single-entity, so they recompute freely). `project()` still returns the load-bearing exact keys `{mu, prob_over, variance_class, data_gaps}` (`scan._blind_projection` + the enricher `pop("data_gaps")` depend on them).

### 4.2 MC replicate count + the TB-as-a-game rule

- **Pin `n=20000`** (combo.py precedent, "~1% MC noise at p~0.5"). High-line ace/DF tail props (P≈0.03–0.05) carry larger *relative* MC error → flag those lower-confidence.
- **"Tiebreak counts as a game" lives in the sim's game counter, not only the grader** (§6.1): a 7-6 set credits the winner **7** games (TB = 13th game), 6 to the loser; a **super-tiebreak final set contributes 1 game**. `simulate_match`'s games count MUST apply this so modeled `Total Games`/`Games Won` match settlement.

---

## 5. Model core + priors (T3: `tennis.py` + `tennis_context.py`)

### 5.1 The two point-win probabilities per matchup

Barnett-Clarke combine with Efron-Morris shrinkage: each player's serve-point-win (vs avg returner) and return-point-win (vs avg server) are **shrunk** (small-sample — mandatory for qualifiers/Challengers), combined against the specific opponent, re-weighted by **surface**, then the pair is **anchored** so the simulated match-win matches a match-win prior. **[CONFIRMED framework]**

**[M2] The anchor source is Elo computed offline from the Sackmann mirror — NOT a live moneyline.** No moneyline feed is wired into scan (DFS books carry none; `leagues.tennis.pinnacle_league=None`; tennis-data.co.uk odds are lagged/HTTP-only → backtest, not live) — this is the exact LoL precedent where `make_lol_enricher` ships `series_p=None`. So **T4 explicitly builds + maintains a surface-blended Elo from the mirror's match results** (the mirror already has every result; Elo is a documented, testable offline computation), and that Elo is the anchor. Point models alone are the *worst* raw match-outcome predictors (Kovalchik 2016), so **un-anchored pricing is gated**: `[GATE #7]` if no Elo anchor is available for a match (both players must have enough rated history), the model **withholds live games/sets pricing** for that match (fail-soft skip with a `data_gap`), rather than shipping an un-anchored point-model price — most damaging for lopsided favorite-vs-qualifier matches, whose blowout-vs-competitive mixture drives Total Games.

### 5.2 Provisional priors **[PROVISIONAL — recompute per tour/surface from the mirror]**

| Quantity | ATP | WTA |
|---|---|---|
| Serve-point-win % (tour avg) | ~64% | ~57% (top-10 ~60%) |
| Hold % | ~80% | ~68–70% |
| Ace rate / service point | ~7–8% | ~3–4% |
| Double-fault rate / service point | ~3% | ~5% |

Surface swings ace rate ~2–3× (fast grass/indoor hard ↑, clay ↓). Use a per-tournament **empirical surface-speed rating** (Tennis Abstract "Speed of Every Surface"). **[GATE #6] the surface-speed report is ATP-only** — WTA surface adjustment is derived in-house from the mirror or left neutral. **Do NOT hand-code an indoor bonus** (refuted — Tennis Abstract found it inconclusive). Recency windows must be **surface-gated** (clay→grass, hard→clay regime changes flip ace rates 2–3×).

### 5.3 Structural first: two-player joint (novel vs all prior sports)

Every prior sport projects one entity vs a team/generic opponent. Tennis needs **both players'** serve+return profiles, the surface, the format, and the Elo anchor. The **enricher (T5) resolves the opponent player** (not a team) and hands the opponent's profile into `stats`; `project(prop, stats)` reads the specific player's stat off the (once-per-match, §4.1) sim.

**[M3] Opponent resolution must NOT rely on `prop["opponent"]`.** Verified: PrizePicks props carry **no opponent** (`prizepicks.parse_projections` never sets one → `opponent=None`), and `collect_props` fetches PP first so `dedupe_props` (collapses on `(league,player,prop_type,line)`, keeps first-seen) yields the **PP dict with `opponent=None`**; Underdog *does* resolve the opponent (SoloGame → other player) but the merge discards it to `platforms`. So the enricher resolves the opponent **independently via the ESPN scoreboard** — searching **both ATP and WTA** endpoints (the DFS board doesn't tag tour) for the day's matches and finding the one containing this player. This requires **name-normalization across DFS ↔ ESPN ↔ Sackmann** ("Carlos Alcaraz" vs "Alcaraz C." vs "Alcaraz"). **Non-resolution fails soft (skip + data_gap); mis-resolution silently misprices** → `[GATE #8]` a **resolution-confidence check**: only price when the normalized name matches a unique scoreboard entry (unambiguous single match); ambiguous/no match → skip. Also **filter Underdog doubles pairs** (names containing `" / "`, e.g. "Arevalo M / Pavic M") before projection — PP filters them, the UD adapter does not.

---

## 6. Data + grading (T4) — the "free or scrapable" verdict

User constraint: **cover all prop families as long as grading is free or scrapable, no paid feed.** Verdict per family:

| Prop family | Free SAME-DAY grading? | Source | v1 |
|---|---|---|---|
| Total Games / Games Won / Total Sets / Sets Won | ✅ YES | **ESPN scoreboard** set-by-set linescore (pipe `6-4\|3-6\|7-5`), no key, datacenter-OK | **live + auto-settled same-day** |
| Aces / Double Faults / Break Points Won | ❌ no free *same-day* | Sackmann mirror `w_ace`/`w_df`/`w_bpSaved`/`w_bpFaced` (batch lag) | **priced + lag-graded** (T+days off the mirror backfill) |
| Fantasy Score / Total Points Won / Service Games Lost / Tiebreaks Won | ⚠️ partial | games/sets same-day; ace/DF components lag | fast-follow / lag on the serve components |

The Sackmann mirror is **free + scrapable** (just lagged) → pricing + lag-grading the serve-stat family **honors** the user's constraint; it is not a paid feed and not an exclusion. Games/sets is the fully same-day-gradeable core. This mirrors the LoL data-layer pattern (the data layer pre-resolves the realized value upstream; the `calib` extractor just reads a key) and the WNBA "graded-for-accuracy" pattern for the lagged family.

**Sources** (all free): **Sackmann mirror** (repos LIVE again, confirmed this session; `atp_matches_YYYY.csv` / `wta_matches_YYYY.csv`; columns `w_ace/w_df/w_svpt/w_1stIn/w_1stWon/w_2ndWon/w_SvGms/w_bpSaved/w_bpFaced` + `score/best_of/surface/tourney_date/minutes` **[CONFIRMED]**; NonCommercial, user-approved personal use); **ESPN scoreboard** (same-day games/sets — `statistics` arrays are empty, linescore is present); **tennis-data.co.uk** (closing odds + game/set counts for backtest/calibration, HTTP-only, no serve stats). Fallbacks for lagged serve stats: Tennis Abstract CGI (`var matchmx` scrape), Sofascore (fragile, LOCAL-ONLY Camoufox) — both ToS-gray, used only if the mirror lag is unacceptable.

### 6.1 Grading edge cases (settlement conventions) **[CONFIRMED]**

- **Tiebreak counts as a game**: 7-6 set = 7 games won / 6 lost.
- **Retirement**: UD voids markets not "unequivocally determined" at stoppage; PP voids unless already determined, and **deems a match to have played 3 sets if a retirement occurs during the 3rd set** (older "credit the healthy player the rest" report is stale — [GATE #4] re-confirm before sizing unders). "Total Games" generally **voids** on a retirement unless already surpassed. Retirements/walkovers ≈ **3–4% of ATP matches** — a real void-rate to model (EV drag on unders).
- **Walkover**: no match → void; walkovers are excluded from datasets, retirements are included with partial stats → per-match serve averages **bias low** unless filtered.
- **Super-tiebreak final set** contributes 1 game to games-won totals by most conventions (confirm per app).
- **[M6] "Break Points Won" is a definitional trap.** Underdog defines it as **games won while the opponent serves = breaks (return games won)**, NOT break-points-as-points. Consequences: (a) grading is a **derived cross-column value** `breaks_by_A = opp_bpFaced − opp_bpSaved` (not a single mirror column); (b) it is **NOT same-day gradeable from ESPN** (a 6-4 set could be 1 break or 2 — irrecoverable from the linescore) → it correctly lives in the **lag family**; (c) **PP's definition is unconfirmed** — if PP means break *points* (points) while UD means *breaks* (games), pooling them under one canonical `"Break Points Won"` corrupts consensus/grading exactly like the DK "break points created" trap. `[GATE #9]` confirm PP-vs-UD "Break Points Won" semantics before pooling; specify the `opp_bpFaced − opp_bpSaved` formula in T4.

### 6.2 [B1 — BLOCKER] The grading loop cannot emit a Void today — this MUST be built in T5

Verified against the code: `grade_pending` (`grade_run.py:11-14`) does `actual = fetch_actual(fields); if actual is None: skipped += 1; continue` — a `None` actual **stays Pending forever and never reaches `determine_result`**, whose only `"Void"` path (`grading.py`) triggers on `actual is None` / `line is None` (unreachable from the loop). So a **retired match** (≈3–4% of ATP) can only resolve as (a) the partial ESPN game count → graded a normal **Win/Loss** (a retired UNDER 22.5 with 15 games played is recorded a model WIN though the book voided + returned stake — **corrupting the accuracy/calibration layer the whole project sizes on**), or (b) `None` → **stuck Pending forever**. Neither is a Void. This is a genuine build blocker the original task list omitted.

**T5 must extend the `fetch_actual → grade_pending → determine_result` contract with a Void sentinel** (e.g. `fetch_actual` returns `("VOID", partial)` that `grade_pending` recognizes and settles Void) **and specify the line-aware asymmetric rule**: on a retired/walkover match, if the realized partial count has **already surpassed the line** (`N > line`), settle the determined side normally; otherwise (`N ≤ line`, outcome not "unequivocally determined") settle **Void**. Also **filter mirror retirement rows** (`Comment=Retired`, partial serve stats) out of the priors/rolling-rate computation and out of the lag-graded ace/DF settlement — included-but-partial rows bias per-match serve averages low. Without this, the retirement-void "edge" (§1) is unrealizable and unders silently mis-grade.

---

## 7. Foundation prereqs + what changes

**Already exists (reuse):** `leagues.tennis` (`enabled=True`, year-round, `pp_league_id="5"`, `ud_sport_id="TENNIS"`, FD `market_style="player-line-in-name"`, `dk_browser.individual=True`) → Feed-2 sourcing already works; `collect_props("tennis", cfg)` fetches both PP + UD. 7 `sources.py` tennis aliases present. `lines.DISPERSION["tennis"]` bucket exists (`{"Total Games": 1.15}`). `_feed1_leagues()` gates on `get_projector` + `in_season` (NOT `enabled`); `_enricher_for` dispatches per league.

**Must change:**
1. `PROJECTORS['tennis']`. **KEY DIFFERENCE vs LoL/CS2: no `enabled=False` safety** — tennis is already Feed-2-enabled + year-round, so `_feed1_leagues` picks it up the instant a projector exists. It's still fail-soft (skipped with a log if no enricher), **but land the projector + enricher together** so tennis doesn't sit registered-but-inert.
2. `scan._enricher_for` tennis branch (`make_tennis_enricher`) — the biggest wiring lift: resolve **both players** (via ESPN, §5.3/M3 — NOT `prop["opponent"]`), each serve/return profile (rolling cache), surface, format, and the **Elo anchor** (§5.1/M2, computed offline from the mirror — no live moneyline); run `simulate_match` **once per match** (§4.1/M4, canonical order + match-key seed, cached) and hand the distribution + opponent into `stats`; filter UD doubles pairs. `project(prop, stats)` reads off the passed sim.
3. `intake.VARIANCE['tennis']` — games/sets = stable; aces/DFs = volatile.
4. **[M5] Do NOT extend `lines.DISPERSION['tennis']` with aces/DFs `c` priors.** The MC projector reads `P(over)` off the empirical sim and **never uses** those `c`'s (they'd be write-only for Feed-1), while Feed-2's `translate_p_over` AND the weekly `calib.fit_all` (fits `c` per `(league, prop_type)`) **do** read `DISPERSION` — so adding aces/DFs would silently change Feed-2 tennis line-gap EV + let the calibrator ship fitted tennis serve-stat `c`'s, breaking the "Feed-2 unperturbed" invariant (§1). Leave the existing `{"Total Games": 1.15}` untouched. (If a tennis prop is ever priced through the `count`/line-gap path instead of the sim, add its `c` then, deliberately.)
5. `calib.REALIZED['tennis']` — extractors reading the data-layer-resolved realized values (games/sets from ESPN same-day; aces/DFs/BP from the lagged mirror; the Break-Points-Won extractor uses the derived `opp_bpFaced − opp_bpSaved`, §6.1/M6).
6. `grade_run_cli` tennis fetch dispatch (ESPN scoreboard) for same-day games/sets auto-settlement (WNBA MAJOR-3 dispatch precedent) **+ the [B1] Void-sentinel grading-loop change** (§6.2 — the `fetch_actual → grade_pending → determine_result` contract must be able to settle Void, with the line-aware asymmetric rule for retired/walkover matches). This is a **shared grading-layer change** (touches `grade_run.py`/`grading.py`), so it needs its own regression check that MLB/WNBA grading is unaffected.
7. `sources.py` — add aliases for any v1-priced currently-unmapped props (`Total Points Won`, `Service Games Lost`, `Tiebreaks Won`, `Fantasy Score`) **only** for those v1 prices; `projectable` MUST equal the exact canonical strings `sources.py` emits (the MAJOR-4 gate trap). Do **NOT** map DK "Player Total Break Points" (= break points *created*, not won) into "Break Points Won".

---

## 8. HARD GATES (no live pricing until each passes)

**[B1 — BUILD BLOCKER, not a runtime gate]** The Void-sentinel grading-loop change (§6.2) must be built in T5 *before* any tennis pick auto-settles, or retired matches silently mis-grade. Listed first because it gates the whole slice's grading integrity.

1. **[GATE #1] `G(p)` empirical-hold calibration** (§3.3) — **`mean(G(pᵢ)) ≈ mean(holdᵢ)`** per-match-then-average (Jensen-corrected, NOT `G(p̄)`) reproduces ~80% ATP / ~68–70% WTA before games/sets go live.
2. **[GATE #2] No free same-day ace/DF/BP grading** (§6) — price + **lag-grade**; never claim same-day settlement for the serve-stat family.
3. **[GATE #3] ATP vs WTA separate calibration** — every mean/dispersion param differs; **ship ATP first**, WTA gated on WTA-file validation.
4. **[GATE #4] PP Fantasy Score formula + retirement rule first-party confirm** — before settlement-grading Fantasy Score or sizing unders on the void asymmetry.
5. **[GATE #5] Sackmann mirror header + update-lag confirm** — confirm literal CSV columns + measured update cadence on the first live pull (LoL OE-header precedent).
6. **[GATE #6] WTA surface-speed hole** — WTA surface adjust derived in-house or left neutral (ATP-only report); no hand-coded indoor bonus.
7. **[GATE #7] Elo anchor availability** (§5.1/M2) — if no offline-mirror Elo anchor exists for a match (insufficient rated history for either player), **withhold live games/sets pricing** (skip + data_gap) rather than ship an un-anchored point-model price.
8. **[GATE #8] Opponent-resolution confidence** (§5.3/M3) — price only when the DFS name normalizes to a **unique** ESPN scoreboard entry across both tours; ambiguous/no-match → skip. Mis-resolution silently misprices.
9. **[GATE #9] "Break Points Won" PP-vs-UD semantics** (§6.1/M6) — confirm both books mean *breaks* (return games won) before pooling under one canonical string; grade via derived `opp_bpFaced − opp_bpSaved`.

---

## 9. v1 scope + limitations (stated honestly, flagged in-code + skill)

- **ATP first.** Prop set **fully live + same-day-graded:** `{Total Games, Games Won, Total Sets, Sets Won}`. Prop set **priced + lag-graded (behind GATE #2):** `{Aces, Double Faults, Break Points Won}`. **Fast-follows:** WTA (after WTA-file validation), `Fantasy Score` / `Total Points Won` / `Service Games Lost` / `Tiebreaks Won` (after the PP-formula confirm + as their components' grading matures).
- All serve/return priors are **PROVISIONAL** tour averages — recomputed per tour/surface from the first mirror pull (§3.3 / GATE #5).
- Set-win is **provably serve-order-independent** (red-team DP result, §3.2), so the Bo3/Bo5 assembly is exact; the *only* omitted effect is physiological set-to-set **momentum** (a deliberate v1 modeling omission, not a math bias) — the MC can carry it later by sharing `p` across sets.
- Pricing is **anchored to offline-mirror Elo**, not a live moneyline; matches lacking an Elo anchor are **not priced live** (GATE #7), a disclosed limitation.
- No same-day serve-stat settlement is a **known, disclosed** limitation, not a silent gap.

---

## 10. Task decomposition (dependency order; each TDD, committed, reviewed)

- **T1** — `edge/projection/tennis_markov.py` (pure): `game_hold(p)`, `p_tiebreak(pA,pB,target)`, `p_set(...)`, `p_match(s, best_of)` (reuse Bo3/Bo5 polys). Tests: the `G(p)` sanity values, monotonicity, `G(0.5)=0.5`, tiebreak/set known-value cases, Bo3/Bo5 round-trips. **GATE #1 test lives here.** (Sonnet.)
- **T2** — `edge/projection/tennis_sim.py` (pure, seeded MC + closed-form sets/match): `simulate_match(...)` per-replicate record (**`n=20000`**, §4.2), `prob_over(line, family)`. The tiebreak DP folds ≥n-n into the two-point-block deuce closed form (§3.2/N2 — no unbounded recursion); the games counter applies **TB-counts-as-a-game** + super-TB=1 (§4.2/N3). Tests vs hand-computed means/percentiles; bimodal-totals assertion; determinism; tiebreak-deuce terminates. (Opus — correlated-components + the deuce/TB rules are subtle.)
- **T3** — `edge/projection/tennis.py` + `tennis_context.py` (model core): ATP/WTA-separate priors (§5.2), Efron-Morris shrinkage, surface weighting, Barnett-Clarke opponent combine, **Elo anchor** (consumed here; built in T4), clamps, fail-soft `data_gaps`, `classify/project/projectable/stat_key`. **`project` reads `prob_over` off the passed once-per-match sim distribution — it does NOT re-simulate** (§4.1/M4); returns exact keys `{mu, prob_over, variance_class, data_gaps}`. Tests: hand-computed `mu` for known (pA,pB,surface,format); clamps; missing-opponent + missing-anchor fail-soft; `projectable` == canonical strings. (Opus.)
- **T4** — `edge/data/tennis.py`: Sackmann-mirror + ESPN-scoreboard + tennis-data.co.uk parsers; **offline Elo build/maintain from mirror results** (§5.1/M2 — the anchor source); **ESPN-based opponent resolution + DFS↔ESPN↔mirror name-normalization** (§5.3/M3); surface tag + rolling serve-rate cache; **retirement-row filtering** (§6.2 — exclude partial-stat rows from priors + lag grading); grading resolution — games/sets same-day, aces/DFs/BP lag (BP via `opp_bpFaced − opp_bpSaved`). Pure parsers + Elo + name-normalizer unit-tested on fixtures; zero network in tests; live fetch LOCAL-ONLY. `REALIZED['tennis']` shape. (Opus.)
- **T5** — wiring/registration (§7 items 1–7) + `make_tennis_enricher` (resolves opponent + Elo anchor, runs `simulate_match` **once per match** cached, filters doubles) **+ the [B1] Void-sentinel grading-loop change** (§6.2, `grade_run.py`/`grading.py` + the line-aware asymmetric rule). **Regression gate:** MLB + WNBA + LoL + CS2 goldens green; **MLB/WNBA grading unaffected by the B1 change**; Feed-2 tennis unperturbed (DISPERSION NOT extended, M5). Land projector + enricher together. (Split B1 into its own sub-commit given it's a shared grading-layer change; Sonnet, with the B1 grading change reviewed carefully.)
- **T6** — skill `### Tennis` (ATP/WTA notes: highest-confidence games/sets, lower-confidence lag-graded aces/DFs; surface/format/fatigue/Elo-anchor/opponent-return mapped to packet fields; DATA SOURCES; WHAT-THE-EDGE-KNOWS seeds — H2H refuted, ranking redundant vs Elo, indoor bonus refuted, DF-leverage → wider dispersion not a mean feature, aces most-liquid → don't fade the line without an informational edge) + enums + rebuild `.skill`; human re-upload. (Sonnet.)

**v1 recommendation carried into the plan:** ATP `{Total Games, Games Won, Total Sets, Sets Won}` fully live; `{Aces, Double Faults, Break Points Won}` priced + lag-graded behind GATE #2; WTA + Fantasy Score as fast-follows.
