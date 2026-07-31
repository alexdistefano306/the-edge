# The Edge — Next Sport Vertical Slice: **NFL** (soccer deferred) — Design Spec

**Status:** design — awaiting user review. **No code written; nothing built from this doc yet.**
**Date:** 2026-07-31
**Program:** spec 3 (per-sport projection models), vertical slice #6. Also unlocks Feed 2 for NFL.
**Predecessors (the playbook this follows):**
`docs/superpowers/specs/2026-07-13-the-edge-wnba-model-multisport-foundation-design.md` (slice #1, built the foundation),
`2026-07-14-the-edge-lol-model-design.md` (#2), CS2 (#3, in the LoL spec's lineage),
`2026-07-14-the-edge-tennis-model-design.md` (#5),
`docs/research/2026-07-11-projection-predictors.md` + `2026-07-12-projection-predictors-addendum.md` (predictor research — covers WNBA/tennis/CS2/LoL/**soccer**; **NFL is not in the research brief**, see §2.6),
`docs/superpowers/specs/2026-07-11-the-edge-multi-sport-ev-design.md` (Feed-2 registry + the pre-wired NFL row).

**Recommendation in one line:** build **NFL** in August 2026 as the next slice; **defer soccer** until a paid or residential-scraped player feed is budgeted (appendix B). This **re-orders** the research brief's `WNBA → LoL → CS2 → Soccer → Tennis` plan, which is stated and justified in §2.

---

## 1. Goal

Ship **NFL end-to-end as one vertical slice** of Feed 1's focus tab, on the same pattern as WNBA/LoL/CS2/tennis: a per-player algorithmic projection whose `mu`/`prob_over` feeds the skill's blind reasoning, ranked and edge-priced by the existing sport-agnostic machinery, auto-graded back into the pick store.

Success = an NFL Sunday slate produces `board.json`/`focus_set.json` rows with real `projection.mu`/`prob_over` per NFL prop tagged `league:"nfl"`, ranked in their own focus quota, reasoned over by a skill section that exists, and auto-settled the following day — with **MLB, WNBA, LoL, CS2, and tennis output unchanged**.

Secondary goal, unique to this slice: **NFL also switches on Feed 2** (`leagues.nfl.enabled = True`), because every sharp-book id it needs is already in the registry. No prior slice delivered both feeds.

---

## 2. Recommendation: NFL over soccer (evidence)

### 2.1 Seasonality / timing (today is 2026-07-31)

| | NFL | Soccer |
|---|---|---|
| Next meaningful slate | Preseason ~**Aug 6**; regular season opens **2026-09-04** (per the program brief — exact Week-1 dates are a TO-VERIFY) | Top-5 European leagues restart **mid-August** 2026; MLS/Liga MX already mid-season |
| Build window fit | **Perfect.** ~5 weeks of offline, fixture-driven build (§6 T1–T4 need no live board) lands before Week 1 | Also plausible — but the blockers below are not timing blockers, they are data blockers that a month does not clear |
| Registry season window | `leagues.nfl.season = ((9,1),(2,15))` already wraps the year correctly (`in_season` handles Sep→Feb) | `leagues.soccer.season = ((1,1),(12,31))` — year-round, so no timing pressure ever; deferring costs nothing seasonal |
| Prop-market size | Largest single-sport prop market of the calendar year; the only sport where DFS prop volume rivals MLB's daily board | Largest *menu* per app, but fragmented across dozens of competitions with per-competition grading truth |

Timing alone favours NFL, but weakly (soccer also restarts in August). The decisive arguments are §2.2–§2.5.

### 2.2 DFS prop-type inventory

**NFL — already pre-wired, ids captured live.** `edge/leagues.py` carries a complete `nfl` row from the 2026-07-11 recon: `pp_league_id "9"`, `ud_sport_id "NFL"`, `pinnacle_league 889`, `fd {event_type 6423, competition_ids (12282733,)}`, `dk_browser {league "88808", page .../football/nfl}`, `kalshi_series ["KXNFLPASSYDS","KXNFLRUSHYDS"]`. The multi-sport EV spec records **"NFL: 4 sources confirmed; UD already lists 812 Week-1 props in July"** — i.e. the boards were populated *in the offseason*, which is why the ids exist at all. `edge/data/kalshi.py` `STAT_MAP` already maps `passing_yards`/`rushing_yards`.

Typical PP/UD NFL menu (from general knowledge — **each string is a TO-VERIFY against a live board, see GATE 3/4**): Pass Yards, Pass Attempts, Pass Completions, Pass TDs, INTs; Rush Yards, Rush Attempts, Longest Rush; Receiving Yards, Receptions, Longest Reception; Rush+Rec Yards; Pass+Rush Yards; Fantasy Score; Kicking Points; and defensive Tackles+Assists / Sacks. Sourcing needs no new adapter work at all — `collect_props("nfl", cfg, app_sources)` already fetches PP by league id and UD by sport id with `mlb_team_names=False`.

**Soccer — no ids at all.** `leagues.soccer` carries `pp_league_id: None`, `ud_sport_id: None`, `pinnacle_league: None`, `fd: None`, `dk_browser: None`. Both DFS apps *do* carry soccer player props (the `leagues.py` docstring says so explicitly for MLS), and `edge/data/parlayplay.py` has a `"soccer": {"SOCCER"}` sport tag while `edge/data/prophetx.py` maps `"soccer": "soccer"` — but the PP league id is **per-competition** (the ParlayPlay comment already flags "soccer's shorts are recon-gated: the live board splits it by competition"), so soccer needs *N* registry rows or a competition-aware row shape, i.e. a **registry schema change**, not a registry entry. That is real, unbudgeted design work before a single prop is sourced.

### 2.3 Stat-data-source availability with offline-testable fixtures

**NFL — the best free stack of any sport in the program.**

| Source | What it gives | Access | Test posture |
|---|---|---|---|
| **nflverse-data** GitHub releases (`github.com/nflverse/nflverse-data/releases`) | Weekly per-player offense stats (completions, attempts, passing_yards/TDs, INTs, carries, rushing_yards/TDs, targets, receptions, receiving_yards/TDs, target_share, air-yards share), **snap counts** (`offense_snaps`, `offense_pct`), rosters, depth charts, play-by-play back to 1999, and `games`/schedules carrying **`spread_line`, `total_line`, `roof`, `surface`, `temp`, `wind`** | Plain HTTPS GET of a release asset (CSV / CSV.GZ / parquet) off the GitHub CDN — no key, no auth, datacenter-friendly | **Exactly the LoL pattern.** `edge/data/lol.py` already fetches Oracle's-Elixir bulk CSVs into a fail-soft `cache/lol/` disk cache; NFL mirrors it into `cache/nfl/`. Parsers pure + fixture-tested, fetchers never called in tests |
| **ESPN site.api NFL** (`site.api.espn.com/apis/site/v2/sports/football/nfl/{scoreboard,summary,injuries}`) | Same-day box score (passing/rushing/receiving splits), **game odds (spread + overUnder → `implied_team_total`/`proj_margin`)**, injury/inactive status | Keyless REST, browser UA only | **Same host and shape as `edge/data/wnba.py`**, which is *proven working from CI* (the weekly `calibrate-dispersion.yml` runs WNBA through it). A trimmed `summary`/`scoreboard`/`injuries` JSON fixture per §7 |

Two independent free sources, one of them already proven datacenter-safe in this repo's CI, and a 25-season archive that makes **offline dispersion fitting possible before launch** (§4.4 — no prior slice could do that).

**Soccer — the research verified the free stack is broken.** From `docs/research/2026-07-11-projection-predictors.md` §5d, all verified live on 2026-07-11:
- **ESPN site.api soccer has NO passes, NO tackles, and NO player-level minutes** ("gap confirmed exactly" on WC event 760511). Minutes/start-probability is the **Tier-1, load-bearing predictor for every soccer count prop** — so the one proven datacenter-safe feed cannot supply the model's most important input, not merely its exotic ones.
- **FBref lost all Opta advanced stats ~Jan 2026** (Stats Perform terminated the agreement) — "do not build on it", and its archive mixes StatsBomb/Opta definitions.
- **The free MLS stats endpoint is 404** on every documented route.
- **API-Football's free tier is not production-viable** (historical seasons only; ~$19/mo Pro is the realistic floor, and current-season coverage is itself unconfirmed).
- Sofascore / FotMob / WhoScored / Understat are all **LOCAL-ONLY residential** (fingerprint-blocking, signed headers, Incapsula, anti-bot stripped pages).

The research's own build-order verdict, unchanged: soccer is **4th of five**, "data availability and tractability are the worst."

### 2.4 Projectability of the main prop types, against the existing primitives

**NFL fits the primitives already in `edge/projection/` with one small addition.**

| NFL prop | Structure | Existing primitive |
|---|---|---|
| Receptions | `Binomial(targets, catch_rate)` — a bounded share of a team's targets, **under-dispersed by construction** | **`edge/projection/binom.py` verbatim.** Its docstring describes exactly this ("bounded partition … `var/mean = 1-p < 1` … no dispersion parameter to fit") for LoL assists |
| Pass Attempts / Completions / Rush Attempts / Targets | Low-to-mid counts off `team_plays × rate`, mildly over-dispersed | `edge/projection/count.py` → `lines._count_survival` (Poisson/NB), the WNBA path |
| **Pass / Rush / Receiving Yards** | `Σ` over attempts of per-attempt yards → **continuous, right-skewed, large mean** | **The one genuinely new piece:** a Normal survival seam over the `lines.phi` CDF that already exists (`edge/lines.py` has `phi`/`phi_inv`, pure `math.erf`, no scipy). ~30 lines, mirroring `count.py`'s floor-and-delegate design |
| Yards variance | `Var = E[A]·Var(y) + Var(A)·E[y]²` | **Law of total variance — already in the repo.** `cs2_context.compound_hs` does precisely this compounding for headshots |
| Rush+Rec Yards, Fantasy Score | Sum of correlated components over a shared opportunity draw | `edge/projection/combo.py` (shared-draw MC), generalized from "shared minutes" to "shared snap share" |
| Opportunity term | `E[snap_pct] × team_plays` — a **point estimate with modest variance**, because NFL starters play ~60–95% of snaps | Structurally the **WNBA `E[min]` analogue**; `wnba_context.expected_minutes`'s recent-window-as-observation / season-as-prior shrink transplants directly |

**Soccer's headline props do not fit, by design.** The research addendum's soccer v1 spec names the structural departure: opportunity is a **bimodal START/SUB minutes mixture** (`P(m) = p_start·f_start(m) + (1−p_start)·p_cameo·f_sub(m)`), so every count prop must **marginalize a latent mixture** rather than plug a point estimate — that is the general `prob_over_compound` engine the WNBA slice deliberately deferred, plus a **start-probability logistic model** that is its own supervised-learning project. And it needs the one input ESPN does not give (minutes). Shots/SOT/goals/saves are individually tractable (NB / shots×shrunk-rate / Binomial-on-shots / NB-saves), but each of them still sits on top of the minutes mixture.

### 2.5 Two structural asymmetries that settle it

1. **NFL delivers both feeds; soccer can only ever deliver Feed 1.** `edge/leagues.py`'s own docstring: *"MLS: no sharp book offers two-sided O/U player props (shots, tackles, etc.) to devig against."* Soccer is **structurally impossible for Feed 2** — a soccer slice is worth half an NFL slice on that axis alone. NFL's Pinnacle/FD/DK/Kalshi ids are all already captured.
2. **Soccer breaks Feed 1's export cadence.** Lineups confirm ~60–75 min pre-kickoff and **Underdog voids the projection if the player does not start** — the research calls this "the dominant failure mode," and notes "the MLB fixed morning-export cadence does not transplant." That is a change to `.github/workflows` scan scheduling and to the whole scan→export→reason→log loop, not a per-sport slice. NFL's inactive list drops ~90 min pre-kickoff too, but (a) starters are known days out, (b) there is **one weekly slate**, so a second pre-kickoff scan is cheap rather than architectural (§5 GATE 5).

### 2.6 Honest weaknesses of the NFL recommendation

- **NFL is not in the predictor research brief.** Every prior slice (WNBA, LoL, CS2, tennis, soccer) had a Tier-1/2/3 predictor hierarchy with adversarially-verified citations and a v1 mean-model spec to build against. NFL has none. This spec's priors and multiplier magnitudes are therefore **stated as judgment calls to be fitted offline from the nflverse archive (§4.4 / GATE 6 / GATE 7), not as verified constants** — which is a *stricter* posture than any prior slice shipped with, but it is unmitigated extra work. **Optional pre-work:** a short NFL predictor-research pass in the existing `docs/research/` style before T3. Recommended but not blocking, because the archive lets the model fit its own coefficients rather than borrow them.
- **Graded-pick accrual is slow.** ~17 games/team/season, one main slate per week. The ≥50-decided-pick calibration bar and `calib.MIN_TRUSTED = 150` will take many weeks on NFL-only volume. Mitigated (not solved) by the offline archive fit and by NFL overlapping MLB through 2026-11-10.
- **Yards props are the most efficiently-priced market in DFS.** The soft-market edge that motivated WNBA does not exist here; NFL props are heavily modelled by the industry. The counter-argument is that this project's edge is the *reasoning layer over a blind packet*, not a numeric-model arms race — but expect thinner edges and hold the graduation bar.
- **Preseason is a trap** (GATE 1): boards post preseason props in August, and preseason usage is unprojectable.

---

## 3. The repeatable slice pattern (as built, five times)

Extracted from WNBA (#1, which built the foundation), LoL/CS2, and tennis. **A new sport is seven mechanical steps plus its own math; no re-refactor of `scan`/`board`/`live` is needed.**

1. **Registry row — `edge/leagues.py::LEAGUES[key]`.** Book ids + `enabled` + `season` window. `enabled` governs **Feed 2 only**. `in_season()` handles year-wrapping windows.
2. **Feed-1 selection — `scan._feed1_leagues()`.** Runs every league with `get_projector(key) is not None` **and** `in_season(cfg)`, *independent of* `enabled`. So a league can be live in Feed 1 while Feed 2 stays off — and a projector registered without an enricher is skipped loudly, never silently emitted un-enriched.
3. **Sourcing — `scan.collect_props(league, cfg, app_sources)`.** Already generic: PP by `pp_league_id`, UD by `ud_sport_id`, plus the bet-target app payloads; every prop tagged `league` *before* `dedupe_props` (key = `(league, player, prop_type, line, platform)`).
4. **Data adapter — `edge/data/<sport>.py`.** Pure parsers + `fetch_*` funnelled through one `_http_get`-style chokepoint; a fail-soft `cache/<sport>/` disk cache (`load_cached*`/`save_cached*` — LoL/tennis); season-to-date reducers; a `realized_for_date` grading resolver; a documented SCHEMA PROVENANCE block splitting CONFIRMED from PROVISIONAL; DNP handling that **drops rather than zero-fills**.
5. **Context module — `edge/projection/<sport>_context.py`.** League priors, shrinkage `K`, and **clamped** matchup multipliers that each default to **exactly 1.0** when their input is missing. Every judgment-call scalar carries a comment saying so.
6. **Projector — `edge/projection/<sport>.py`,** exporting `classify` / `project(prop, stats) -> {mu, prob_over, variance_class, data_gaps} | None` / `PROJECTABLE` / `STAT_KEY`, registered in `edge/projection/registry.py::PROJECTORS` (eagerly if it doesn't import `registry`, else via `_LAZY_PROJECTORS`). **Pure math — no fetching.** Distributions come from `count.py` (Poisson/NB), `binom.py` (under-dispersed shares), `combo.py` (shared-draw MC), or a bespoke engine (`tennis_markov`/`tennis_sim`, `cs2_rounds`).
7. **Enricher — `scan.make_<sport>_enricher(cal_weights)` + a `_enricher_for` branch.** Owns all I/O: `_memoize_once` for once-per-run bulk loads, `_SingleFlight` for per-entity fetches shared across concurrently-enriched props, every lookup fail-soft to neutral + a `data_gaps` string, returning either the enriched dict (`projection`/`inputs`/`recent_form`/`splits`/`opponent_context`/`conditions`/`matchup`/`data_gaps`) or `{"skip_reason": ...}`.
8. **Registration sites (all league-scoped already).** `intake.VARIANCE[league]` (lowercased keys) · `lines.DISPERSION[league]` + `lines.CALIBRATED[league]` · `calib.REALIZED[league]` (composite extractors allowed) · `grade_run_cli.DISPATCH["<Sport>"] = (fetch_actual, gradeable_prop_types)` · `sources.STAT_ALIASES` (canonical strings incl. DK's `"<Stat> O/U"` forms) · `app_enums.<SPORT>_KEY_FACTORS` (**additive only, never rename**) · `calibrator.N_WEIGHTS` (absent ⇒ `load_calibration` returns `None` with no network call ⇒ `cal_p=None` ⇒ ranks on raw `prob_over`).
9. **Verification gates + dispersion hook.** Hard gates block live pricing until each passes; dispersion `c` ships as a documented conservative prior and is later **fitted** by the weekly `calib.fit_all` (`n≥50` provisional, `MIN_TRUSTED=150` shippable, CI must exclude the prior, cross-line log-loss must improve) — then the `(league, prop_type)` pair is added to `lines.CALIBRATED` to earn full confidence in the discrepancy zone.
10. **Skill layer + human step.** A `### <Sport>` section in `the-edge-SKILL-v3.0.md` (highest-confidence categories → lower-confidence with quantified deltas → situational factors with sources → which packet fields are pre-fetched vs self-sourced), DATA SOURCES rows, WHAT-THE-EDGE-KNOWS seeds, packet sub-shape, Key-Factors tags. **Committing the repo file ships nothing** — the user re-uploads the rebuilt `.skill`.

**Two hard-won cross-slice lessons this spec inherits:**
- **[tennis M5]** Do not add `lines.DISPERSION[league]` keys the Feed-1 projector never reads *if* that league is Feed-2-enabled — `translate_p_over` **and** the weekly `calib.fit_all` both read `DISPERSION`, so write-only keys silently move Feed-2 EV and let the calibrator ship fits for stats the model doesn't price. (§4.4 resolves this deliberately for NFL, which *is* going Feed-2-enabled.)
- **[tennis MAJOR-4]** `PROJECTABLE` must equal the **exact canonical strings `sources.canonical_stat` emits** from the live boards, or the projector is inert. (GATE 4.)

---

## 4. NFL vertical-slice design

### 4.1 League registry config (`edge/leagues.py::LEAGUES["nfl"]`)

The row exists. Changes:

```
"nfl": {
  "label": "NFL", "enabled": False → True (T6 ONLY, behind its own gate), 
  "season": ((9, 1), (2, 15)),           # KEEP — deliberately excludes preseason (GATE 1)
  "pinnacle_league": 889,                # captured 2026-07-11, offseason — TO-VERIFY live
  "pp_league_id": "9",                   # TO-VERIFY on a live Week-1 PP board (GATE 3)
  "ud_sport_id": "NFL",                  # TO-VERIFY on a live Week-1 UD board (GATE 3)
  "mlb_team_names": False,               # correct as-is
  "kalshi_series": ["KXNFLPASSYDS", "KXNFLRUSHYDS"],   # PLAUSIBLE, NOT live-verified
  "fd": {"event_type": 6423, "competition_ids": (12282733,), "tabs": None,
         "market_style": "player-dash-stat"},          # competition_ids is a 2026 id — TO-VERIFY
  "dk_browser": {"league": "88808", "page": ".../leagues/football/nfl",
                 "subcat_hints": None, "individual": False},   # subcat_hints likely needed (see below)
}
```

Notes / decisions:
- **`enabled` stays `False` for the whole Feed-1 build** (T1–T5) — Feed 1 keys off `get_projector` + `in_season`, so NFL prices in Feed 1 without ever entering `ev_board.json`. Flipping it is **T6, a separate commit with its own Feed-2 golden regression** (the LoL/CS2 `§3a P2` precedent).
- **Season window stays `(9,1)–(2,15)`.** Consequence: `_feed1_leagues()` will not select NFL until Sep 1, so T1–T5 cannot smoke-test against a live board in August. **Decision: accept it** — the slice is fixture-driven by design (§7), and a live board smoke test is GATE 3, run on a real Week-1 slate. If a local dry run is wanted earlier, add a **local-only `--league <key>` argv to `edge/scan.py`'s `__main__`** (today it parses only `--publish`) rather than widening the season window; a widened window would let a cloud cron price preseason props (GATE 1 violation).
- `dk_browser.subcat_hints` is `None` today. DK's NFL page has many subcategories; expect to need hints (the WNBA/tennis rows both carry them). Local-only lane, so this is a fast-follow, not a blocker.

### 4.2 Data sources — `edge/data/nfl.py` (new)

Two sources, one adapter, mirroring `edge/data/wnba.py` (ESPN) fused with `edge/data/lol.py` (bulk CSV + disk cache).

**A. nflverse-data release assets (bulk, weekly cadence) — the rate/usage substrate.**
- Needed: weekly per-player offense stats; **snap counts** (`offense_snaps`, `offense_pct`); rosters/depth charts (position + role); `games`/schedules (`spread_line`, `total_line`, `roof`, `temp`, `wind`); play-by-play (offline fitting only, §4.4 — **not** fetched at scan time).
- **[GATE 2] Exact release tags, asset filenames, and column names are TO-VERIFY on the first live pull.** nflverse has renamed assets across versions (e.g. the weekly-player-stats asset has appeared under more than one name), so this spec deliberately does **not** hard-code them — same posture the LoL slice took with the Oracle's-Elixir CSV headers, and the tennis slice with the Sackmann columns. The adapter records a SCHEMA PROVENANCE block splitting CONFIRMED from PROVISIONAL.
- **Fetch/caching:** one `_http_get` chokepoint; each asset pulled **once per scan run** via `_memoize_once` at the enricher layer; normalized rows written to a fail-soft `cache/nfl/<asset>.json` (`load_cached`/`save_cached`, byte-for-byte the `edge/data/lol.py` contract: a live-fetch failure falls back to the last cache and logs, never crashes). Weekly-updating files make a stale cache nearly free — a Sunday scan on Tuesday's cache is still correct for everything except that week's injuries.
- **Licensing:** nflverse data is community-released with an attribution expectation. **Flagged for a case-by-case read before merge** (§3.6 of the WNBA spec set this precedent); add an attribution line to the adapter docstring and the runbook. Non-blocking but must not be skipped.

**B. ESPN site.api NFL (per-slate) — odds, injuries, same-day grading.**
`.../sports/football/nfl/scoreboard?dates=YYYYMMDD` → game ids + `competitions[].odds[]` (`spread`, `overUnder`) → `implied_team_total` + `proj_margin`, exactly as `wnba.parse_game_lines` does. `.../summary?event={id}` → the player box score (passing/rushing/receiving groups) for `realized_for_date` → `calib.REALIZED['nfl']` and `grade_run_cli`. `.../injuries` → status per player. Same host and header discipline as `edge/data/wnba.py`, which is already proven from CI.

**Adapter surface (pure unless named `fetch_*`):**
`parse_player_week_csv` · `parse_snap_counts_csv` · `parse_schedule_csv` (spread/total/roof/wind) · `parse_roster_csv` (position/depth) · `reduce_season_usage(rows)` → per-player `{attempts, targets, carries, receptions, yards, snaps, games}` · `recent_usage(rows, n)` (the recent-window role signal, mirroring `wnba.recent_minutes`) · `team_aggregates(rows)` → per-team plays/pass-rate/yards-allowed · `parse_boxscore_stats` (ESPN summary) · `parse_injuries` · `parse_game_lines` · `realized_for_date` · thin `fetch_*` wrappers.

**Hard rules honoured:** zero network in tests (every `fetch_*` funnels through the chokepoint and is never called from a test); **never zero-fill a bye week or an inactive** into a realized series (the WNBA DNP precedent — zero-filling biases dispersion low); name-join risk documented (NFL rosters carry `Jr./III/II` suffixes and `.` initials that the WNBA adapter never had to handle — the join is a real named risk here, not a footnote).

### 4.3 Projector v1 scope — `edge/projection/nfl.py` + `nfl_context.py` (new)

**Prop tiers.**

| Tier | Props | Status in v1 |
|---|---|---|
| **A — priced + graded** | Pass Yards, Rush Yards, Receiving Yards, **Receptions**, Pass Completions, Pass Attempts, Rush Attempts | Full v1 |
| **B — priced, graded, lower confidence** | Rush+Rec Yards, Pass+Rush Yards | Combo path (`combo.py`), flagged `volatile` |
| **C — sourced + gradeable, NOT priced (`project` → `None`)** | Pass TDs, Rush/Rec TDs, Anytime TD, INTs, Longest Rush/Reception, Kicking Points, Fantasy Score, defensive Tackles/Sacks | **Out of v1** (GATE 8/9) — see §4.6 |

**Mean model (`nfl_context.py` holds every prior, K, and clamp).**

```
# opportunity, the WNBA E[min] analogue
E[snap_pct]  = shrink(recent_snap_pct, recent_games, prior=season_snap_pct, pseudo≈2)
team_plays   = shrink(team plays/game) · pace_mult(total_line)
pass_rate    = shrink(team pass rate) · script_mult(own_spread)
E[att]       = team_plays · pass_rate                      # QB
E[carries]   = team_plays · (1 − pass_rate) · shrink(rush_share) · E[snap_pct]/ref
E[targets]   = E[att] · shrink(target_share) · E[snap_pct]/ref

# per-opportunity rate, shrunk to a POSITION prior
rate         = (obs_total + prior_per_opp · K) / (obs_opportunities + K)

mu           = E[opportunity] · rate · Π(clamped multipliers, default exactly 1.0)
```

**Multipliers — all clamped, all neutral-on-missing, all `data_gaps`-flagged (the `wnba_context` contract verbatim):**
- `env_mult = (implied_team_total / league_avg_team_total)^α`, clamp `[0.85, 1.20]`. Gated on ESPN odds availability; neutral + `data_gap` when the slate has no odds yet.
- `script_mult` on `pass_rate` = `clamp(exp(−k_script · own_spread), 0.88, 1.15)`. Trailing teams pass more; favourites run more. **`k_script` MUST be fitted from play-by-play, not guessed (GATE 7)**; ships neutral if the fit fails.
- `def_mult` = opponent yards-allowed-per-play vs league, **split pass-defence vs rush-defence only**, clamp `[0.88, 1.15]`. The WNBA slice found position-specific DvP refuted; the pass/rush split is a different and well-established distinction, but per-position (WR1/TE/slot) DvP stays **out** of v1.
- `wind_mult` on passing yards, gated on `roof == outdoors` and a wind threshold, clamp `[0.90, 1.02]`. Magnitude fitted offline or shipped neutral — **no hand-coded bonus** (the tennis GATE-6 lesson).
- No home/away player feature — the market total carries HCA (WNBA precedent).

**Distributional assumptions.**

| Family | Law | Module |
|---|---|---|
| Yards (pass/rush/rec) | **Normal** with `μ` above and `σ` from the law of total variance: `Var = E[A]·Var(y_per) + Var(A)·E[y_per]²` | **new `edge/projection/normal.py`** → `1 − lines.phi((line − mu)/sigma)`; the compounding mirrors `cs2_context.compound_hs` |
| Receptions | **Binomial(round(E[targets]), catch_rate)** — under-dispersed by construction, `var/mean = 1−p` | **`edge/projection/binom.py` as-is** |
| Attempts / Completions / Carries | Poisson / NB at `c` from `lines.dispersion_c(prop, "nfl")` | `edge/projection/count.py` |
| Rush+Rec / Pass+Rush Yards | Shared-opportunity Monte Carlo, seeded, deterministic | `edge/projection/combo.py`, generalized from "shared minutes draw" to a shared team-plays/snap-share draw. **v1 assumption stated in-code, as WNBA did:** components independent *given* the shared draw |

**Normal-path conventions to state explicitly in `normal.py`:** yards lines are conventionally half-integers so there is no integer-boundary ambiguity; a whole-number line uses `P(X > line)` strictly (no continuity correction), matching `count.prob_over`'s strictly-greater convention; `sigma <= 0` returns a documented degenerate result rather than dividing by zero; rush yards can be **negative**, so the Normal's left tail is a feature, not a bug (which is another reason not to force yards through the count family).

**Why not just use NB for yards?** `c·sqrt(mu)` *can* numerically reach a passing-yards sd (`c ≈ 4.4` at `mu = 250`), but an NB on yards is a shape misfit (yards are not a count of events; the mean–variance link is wrong across the range) and it makes `c` do two jobs at once. The Normal seam is 30 lines and honest. **This is the only new distributional primitive the slice needs.**

### 4.4 Dispersion / `σ` — the first slice that can ship a **fitted** parameter

Every prior slice shipped conservative priors and waited for `calib` (WNBA waited ~8 days for its first fitted `c`; LoL/CS2/tennis are still on priors). NFL has **25 seasons of free play-by-play**, so:

- **Fit the yards `σ` model offline** on seasons ≤ 2024, **validate out-of-sample on 2025** with cross-line log-loss — mirroring `edge/calib.py`'s own validation discipline. **No live yards pricing on an unvalidated σ (GATE 6).**
- **Honest caveat, stated in the doc and in-code:** an archive fit is *not* the same thing as `calib.fit_dispersion`, which inverts **realized DFS/book lines** to `mu` and fits `c` against them. The archive fit removes the "ship a guess" problem; it does not remove the need for `calib` to refine against the market later.
- **`lines.DISPERSION['nfl']` — add deliberately, not write-only.** Unlike tennis ([M5]), NFL **will** be Feed-2-enabled, so `translate_p_over`'s line-gap translation genuinely needs `c` for NFL prop types, and having `calib.fit_all` fit NFL `c` from realized props is **wanted**. Register conservative priors for the count props (Receptions, Completions, Attempts) and for the yards props (used by Feed 2's `c·sqrt(mu)` Normal path). **In-code note required:** Feed 1's projector uses its own archive-fitted `σ` for yards and does **not** read the yards `c` — exactly the documented-placeholder pattern `DISPERSION['cs2']["Headshots (Maps 1-2)"]` already uses, so the calibrator never falls an over-dispersed stat to `DEFAULT_DISPERSION = 1.0`.
- **`lines.CALIBRATED['nfl']`** stays **empty** at launch (an archive fit is not a market fit); entries are added per-prop-type only when `calib.fit_all` clears `MIN_TRUSTED` with a CI excluding the prior and improving cross-line log-loss.
- **`calibrator.N_WEIGHTS`** gets **no** `nfl` entry ⇒ `scan.load_calibration('nfl')` returns `None` with no network call ⇒ `cal_p = None` ⇒ NFL ranks on **raw `prob_over`** in its own per-league focus quota. Identical to every non-MLB league today.

### 4.5 Enricher — `scan.make_nfl_enricher(cal_weights)` + `_enricher_for` branch

Structure mirrors `make_wnba_enricher` (the closest analogue) with LoL's bulk-load handling:

- `_memoize_once`: the nflverse weekly-stats load, the snap-counts load, the roster/depth load, the schedule/game-lines load, the ESPN injuries pull, and the derived `team_aggregates` — **once per run each**, so a 24-worker pool cannot double-fetch a release asset or read a half-populated dict.
- `_SingleFlight`: per-player usage/rate profile; per-team aggregate lookup. Distinct keys fetch concurrently; a raising fetch caches the fail-soft default.
- `stats` handed to `project`: `{usage, recent_usage, recent_games, snap_pct, recent_snap_pct, position, team_plays, pass_rate, implied_team_total, proj_margin, own_spread, opp_def_pass, opp_def_rush, roof, wind, injury_status}` — every optional key `None`-able, every `None` producing a neutral multiplier **and** a `data_gaps` string.
- **Skip reasons (each explicit, never a silent drop):** `not_projectable` · `insufficient_history` (rookie / no snaps / `games <= 0`) · `position_mismatch` (a Pass-Yards prop on a non-QB — a cheap, high-value guard NFL needs and no prior sport did) · `on_bye` (no game this week) · `inactive_or_out` (ESPN status Out/Doubtful — GATE 5) · `preseason_not_priced` (GATE 1) · `budget_exceeded` (handled by `build_board`).
- `inputs` block: `{"model": "nfl_v1", "season": SEASON, "week": …, "games_sampled": …, "snap_pct": …, "team_line_available": bool, "position": …}`.
- `matchup` / `conditions` / `opponent_context` carry the blind-safe context the skill packet needs (§4.7). **Nothing line-derived enters the reasoning view** — `_to_reasoning_packet` + `_blind_projection` already enforce this; the enricher must not smuggle a book-line-derived field into `matchup`.

### 4.6 Out of scope (this slice) — explicit

- **All Tier-C props** (§4.3): TDs (any flavour) — a 0.5-line TD prop is a Bernoulli needing a red-zone/goal-line model, and pricing it off a yards model is a category error (**GATE 8**); INTs; Longest Rush/Reception (extreme-value, needs a max-distribution, not a sum); Kicking Points; Fantasy Score (**GATE 9** formula confirm first); defensive Tackles+Assists / Sacks.
- **Preseason** pricing of any kind (GATE 1). **College football**, XFL/UFL, and any non-NFL football.
- **Per-position DvP** (WR1/slot/TE splits); **per-route/alignment data**; air-yards/aDOT modelling beyond what a shrunk yards-per-target already implies.
- **An NFL calibrator** (`cal_p`) — ranks on raw `prob_over` until graded NFL picks accrue.
- **Live in-game pricing** (Feed 3 / `edge.live_run_cli`) — no change.
- **Paid sources** (PFF, SIS, FantasyPros, Sportradar) and **any LOCAL-ONLY scrape** for NFL: the two free sources cover v1 by design.
- **Dashboard UI work** beyond what the existing `league` field already gives (`dashboard/lib/evBoard.ts::LEAGUE_ORDER` already lists `"nfl"`).
- **Changes to the general `prob_over_compound` engine** or the conditional-dispersion calib mode — still deferred; NFL's opportunity is a point estimate with variance folded in via the law of total variance, so it needs neither.
- **Soccer**, in every form (appendix B).

### 4.7 Skill v3.x NFL layer

Additive, following the WNBA §4.3 / tennis T6 template exactly. `the-edge-SKILL-v3.0.md` already carries `### NBA`, `### NHL`, `### MLB`, `### WNBA`, `### LoL`, `### CS2`, `### Tennis` — it needs **`### NFL`**, placed in the same 3-part shape:
1. **Highest-confidence categories:** receptions and attempts (bounded, opportunity-driven); rushing yards for an established lead back.
2. **Lower-confidence, with quantified deltas:** receiving yards (target-share volatility + big-play tail); passing yards in wind; anything behind a Questionable tag.
3. **NFL situational factors, each with its source:** game script off the spread (pre-fetched), snap-share trend (pre-fetched), inactive list ~90 min pre-kickoff (**self-sourced — the skill must check it**), weather/roof (pre-fetched), backup-promotion after an injury (self-sourced), short week / Thursday-night rest (self-sourced).
Plus: PRE-ANALYSIS Tier-3 rows and DATA SOURCES entries with literal search-query templates; **WHAT THE EDGE KNOWS** seeded with NFL cautions (yards markets are the *most* efficiently priced — do not fade a line without an informational edge; TD props are not priced by this model at all, so any TD verdict is pure reasoning; a Questionable RB1 changes the *distribution*, not just the mean); the packet `matchup`/`conditions` NFL sub-shape; `app_enums.NFL_KEY_FACTORS` (additive candidates: `game-script`, `snap-share`, `target-share`, `inactive-list`, `weather-wind` — **never rename an existing tag**); pick-store `Sport` value `"NFL"` and the NFL prop-type strings.
**Human step:** the user re-uploads the rebuilt `.skill` and confirms the pre-flight banner. Committing the repo file ships nothing.

---

## 5. Verification gates (NFL) — no live pricing until each passes

1. **[GATE 1] No preseason pricing.** Season window stays `(9,1)–(2,15)`; preseason boards may be sourced but every prop returns `skip_reason: preseason_not_priced`. Preseason snap distributions do not predict regular-season usage.
2. **[GATE 2] nflverse asset + schema confirm** on the first live pull — exact release tags, asset filenames, and column names (the LoL Oracle's-Elixir-header and tennis Sackmann-column precedents). No schema-locking a guessed column name.
3. **[GATE 3] Live board id verify** — `pp_league_id "9"`, `ud_sport_id "NFL"`, and the FD `competition_ids` were captured **in the offseason (2026-07-11)**. Confirm each against a real Week-1 board before trusting sourcing counts.
4. **[GATE 4] Canonical prop-type string audit.** `PROJECTABLE` must equal the **exact** strings `sources.canonical_stat` emits for the live PP/UD/DK NFL boards, including DK's `"<Stat> O/U"` forms. Add `STAT_ALIASES` entries for every v1-priced prop and **only** those. (The tennis MAJOR-4 trap: a mismatch makes the projector silently inert.)
5. **[GATE 5] Inactive/injury timing.** Never price a player whose ESPN status is Out/Doubtful (`skip_reason: inactive_or_out`); flag Questionable with a `data_gap`. Operationally, the slate must be re-scanned inside ~2 h of kickoff before picks are placed — a weekly slate makes this cheap. A Sunday-morning-only scan is a known mis-pricing path, not an acceptable one.
6. **[GATE 6] σ validated out-of-sample.** Fit on seasons ≤ 2024, validate cross-line log-loss on 2025. No live yards pricing on an unvalidated σ.
7. **[GATE 7] `k_script` fitted, not guessed.** Pass rate vs own spread, fitted from play-by-play with the clamp holding across the observed spread range. Ships **neutral** if the fit fails — never a plausible-looking guessed coefficient.
8. **[GATE 8] TD/anytime props withheld** until a red-zone/goal-line model exists. `project` returns `None` for them (gradeable, not priced).
9. **[GATE 9] PP/UD Fantasy Score + Kicking Points formulas** first-party confirmed before either is priced *or* settlement-graded (WNBA + tennis precedent).
10. **[GATE 10] Bye weeks and inactives are dropped, never zero-filled** into realized series or season-to-date rates (the WNBA DNP precedent — zero-filling biases dispersion low and fabricates unders).
11. **[GATE 11] Feed-2 enablement is its own gate.** `enabled: True` lands only after the Feed-1 slice is green **and** the `ev_golden` regression shows the only NFL effect is additive NFL rows — no perturbation to MLB/WNBA/tennis EV.
12. **[GATE 12] Name-join audit.** Suffixes (`Jr.`, `III`), initials (`A.J.`), and mid-season team changes must be measured as a join-miss rate against a real board before pricing at volume; a silent join miss looks like "insufficient history," not like a bug.

---

## 6. Task decomposition (dependency order; each TDD, committed, PR-reviewed)

Sized for follow-up implementation agents. `→` marks a dependency. **T1–T4 need no live board**, so they fit the August window entirely.

| Task | Scope | Depends | Suggested model |
|---|---|---|---|
| **T0** | **Live recon (human/local, when preseason boards post ~Aug 6):** capture a real PP + UD NFL board; record exact `stat_type` strings, `pp_league_id`, `ud_sport_id`, FD `competition_ids`, DK subcategory labels, and a trimmed payload into `docs/recon/`. **Satisfies GATE 3, feeds GATE 4.** No code. | — | human + local run |
| **T1** | `edge/projection/normal.py` (pure, ~30 lines): `prob_over(line, mu, sigma)` over `lines.phi`, plus the compound-moment helper `compound_moments(e_a, var_a, e_y, var_y)` (law of total variance, mirroring `cs2_context.compound_hs`). Tests: hand-computed tail values, monotonicity in `mu`/`sigma`, `sigma<=0` degenerate path, strictly-greater convention matches `count.prob_over`, negative-line/negative-mean sanity. | — | Sonnet |
| **T2** | `edge/data/nfl.py`: all parsers (nflverse weekly stats, snap counts, schedules incl. spread/total/roof/wind, rosters/depth; ESPN scoreboard/summary/injuries), `reduce_season_usage`, `recent_usage`, `team_aggregates`, `realized_for_date`, the `cache/nfl/` fail-soft disk cache, the SCHEMA PROVENANCE block, bye/inactive drop-not-zero-fill, the name-join normalizer + a join-miss counter. Pure parsers fixture-tested; **zero network in tests**; `fetch_*` never called from a test. **Largest surface in the slice.** | — (schema confirmed by T0/GATE 2) | Opus |
| **T3** | `edge/projection/nfl_context.py`: position priors, shrinkage `K`s, `E[snap_pct]` shrink, `env_mult`/`script_mult`/`def_mult`/`wind_mult` (all clamped, all neutral-on-missing), the yards `σ` model. **Plus the offline fitting script** (play-by-play → `k_script`, per-position `Var(y_per)`, σ table) **and its out-of-sample validation** — GATE 6 + GATE 7 live here. Every judgment-call scalar comment-flagged as such. | T2 | Opus |
| **T4** | `edge/projection/nfl.py`: `classify` (position family) / `project` / `PROJECTABLE` / `STAT_KEY`, routing yards→`normal`, receptions→`binom`, attempts→`count`, combos→`combo`; returns exactly `{mu, prob_over, variance_class, data_gaps}`; Tier-C props return `None`. Register in `PROJECTORS` (eager — it must not import `registry`). Tests: hand-computed `mu` per prop family, clamp behaviour, every fail-soft path, `PROJECTABLE` equals the canonical strings. | T1, T3 | Opus |
| **T5** | Wiring: `scan.make_nfl_enricher` + `_enricher_for` branch; `intake.VARIANCE['nfl']`; `lines.DISPERSION['nfl']` (+ the "Feed-1 does not read the yards `c`" note, §4.4); `calib.REALIZED['nfl']`; `grade_run_cli.DISPATCH["NFL"]` + `nfl_fetch_actual`/`nfl_gradeable_prop_types`; `sources.STAT_ALIASES` NFL entries; `app_enums.NFL_KEY_FACTORS`; optional local-only `--league` argv. **Regression gate: MLB golden + WNBA/LoL/CS2/tennis scan tests + `ev_golden` all green; MLB/WNBA/tennis grading unaffected.** Land projector + enricher together (a registered projector with no enricher is inert-but-logged). | T4 | Sonnet |
| **T6** | **Feed-2 enablement, its own commit:** `leagues.nfl.enabled = True` + `ev_golden` regression showing only additive NFL rows. Behind **GATE 11**. | T5 | Sonnet |
| **T7** | Skill `### NFL` section + DATA SOURCES + WHAT-THE-EDGE-KNOWS seeds + packet sub-shape + Key-Factors tags + pick-store `Sport`/prop-type vocabulary; rebuild the `.skill` ZIP + a one-line upload checklist. **Human re-uploads.** | T5 | Sonnet |
| **T8** (optional, recommended) | A short NFL predictor-research pass in the `docs/research/` house style (Tier 1/2/3 with adversarially-verified citations), to replace §2.6's judgment calls with sourced ones. Best run **before T3**. | — | Opus + web |

**Suggested calendar:** T0 when preseason boards post (~Aug 6) · T1–T2 first half of August · T3–T4 second half · T5 late August · T6–T7 the week before Week 1 · **go-live on a Sunday slate, not the Thursday/Friday opener** (one game is not a slate, and GATE 5's re-scan discipline is worth rehearsing on a full board).

---

## 7. Testing strategy

- **Regression first.** MLB's golden fixture (`tests/test_scan_golden_mlb.py`) plus the WNBA/LoL/CS2/tennis scan tests and `tests/fixtures/ev_golden.json` are the gate on every task that touches shared code. NFL is purely **additive** — no existing league's `mu`/`prob_over`/`cal_p`/ranking/packet shape may move.
- **Offline, always.** New fixtures in `tests/fixtures/nfl/`: trimmed nflverse CSV rows (a handful of players × 3 weeks), one trimmed ESPN `summary` JSON, one `scoreboard` JSON with odds, one `injuries` JSON. No test may call a `fetch_*`.
- **Unit level:** `normal.prob_over` and `compound_moments` against hand-computed values; `nfl_context` multipliers at their clamp edges and at every missing-input neutral path; `nfl.project` against hand-computed `mu` for one QB / one RB / one WR line; `PROJECTABLE` == canonical-string assertion (GATE 4 as a test); the combo path seeded and deterministic.
- **Enricher level:** monkeypatched data layer (the `tests/test_scan_wnba.py` pattern) asserting each `skip_reason` fires, that a failed bulk load degrades to neutral + `data_gaps` rather than raising, and that `_memoize_once`/`_SingleFlight` are actually used (no per-prop refetch).
- **Grading level:** `nfl_fetch_actual` against the ESPN fixture; a bye/inactive row returns `None`, **never `0`**.
- **Fitting level:** the offline σ/`k_script` fit ships with its out-of-sample validation as a **committed report** under `docs/calibration/`, matching `dispersion-2026-07-11`/`-07-19`'s format — the number in the code must be traceable to a reviewed report.

---

## 8. Deliverables

1. **Code PRs** (branch → PR → merge, per the standing reversible-by-default preference), one per task in §6.
2. **A calibration report** under `docs/calibration/` for the archive-fitted σ and `k_script` (GATE 6/7 evidence).
3. **A recon note** under `docs/recon/` from T0 (GATE 3/4 evidence).
4. **Skill artifact:** updated `the-edge-SKILL-v3.0.md` + rebuilt `.skill` ZIP + upload checklist (**user deploys**).
5. **Runbook update** (`docs/the-edge-runbook.md`): the NFL weekly cadence, the pre-kickoff re-scan discipline (GATE 5), and the nflverse attribution note.

---

## Appendix A — Open questions for the user (before any build starts)

1. **Approve the re-order?** This spec moves NFL ahead of soccer in the spec-3 build order. Soccer is not cancelled — it is gated on a data budget (appendix B).
2. **Run T8 (NFL predictor research) first?** Recommended. Every prior slice had a verified predictor hierarchy; NFL currently does not, and §2.6 is honest that this spec's magnitudes are judgment calls pending the offline fit.
3. **nflverse attribution** — confirm the attribution/licensing line before merge (§4.2 A).
4. **Go-live slate** — Sunday Week 1 rather than the opener, per §6?
5. **Feed 2 for NFL (T6/GATE 11)** — flip in the same window, or hold until Feed 1 has graded NFL picks?

---

## Appendix B — Soccer assessment (kept, not lost)

Deferred, not rejected. Everything below is from the verified research (`docs/research/2026-07-11-projection-predictors.md` §5, `2026-07-12-...-addendum.md` soccer section) plus this repo's own state, so a future slice starts here rather than from scratch.

**What soccer has going for it.** The **largest prop menu** of any sport (shots, SOT, passes attempted, tackles, goals, assists, G+A, shots assisted, crosses, clearances, dribbles, GK saves, Fantasy Score), year-round club + international calendar, and **PrizePicks' Fantasy-Score formulas verified verbatim** (outfield 10/goal, 5/assist, 1/shot, 1/SOT, 0.05/pass attempted, 1/tackle, 1/clearance, 1/dribble, 0.5/cross, 0.5/shot assisted, −0.5/foul, −1/YC, −2/RC; GK 5 start + 2/save + 5 clean sheet − 2/goal conceded). A genuinely useful pricing shortcut is already established: **"DFS O/U 1.5 shots" == sportsbook "2+ shots"**, so a devigged book 2+/3+ price *is* the fair DFS probability with **no distribution model needed** — which makes shots/SOT the highest-confidence entry point on days books post those markets.

**The four blockers, in order.**
1. **The only datacenter-safe player feed cannot supply the model's most important input.** ESPN site.api soccer has **no player minutes, no passes, no tackles** (verified live 2026-07-11; team level has all three). Minutes/start-probability is Tier-1 load-bearing for every count prop.
2. **Every rich free source is LOCAL-ONLY residential** (Sofascore fingerprints datacenter traffic, FotMob needs signed headers, WhoScored is Incapsula-walled, Understat now serves an anti-bot stripped page, FBref 403s datacenter *and* lost Opta in Jan 2026, the free MLS endpoint 404s). The paid floor is **API-Football Pro ~$19/mo with unconfirmed current-season coverage**, or Sportmonks ~EUR 29/mo + ~EUR 24/mo xG.
3. **Lineup timing breaks Feed 1's cadence.** Lineups confirm ~60–75 min pre-kickoff and **Underdog voids the projection if the player does not start** — the research names this the dominant failure mode and states the fixed morning-export cadence does not transplant. This is a scan-scheduling/architecture change, not a slice.
4. **Feed 2 is structurally impossible.** `edge/leagues.py`'s own docstring: no sharp book offers two-sided O/U soccer player props to devig against. A soccer slice can never deliver the second feed.

**Secondary complications.** Grading truth fragments by **app × competition** (Underdog uses Opta for domestic/UEFA/international but **SofaScore & FotMob for Liga MX / Argentine Primera / women's leagues**), so `REALIZED` would have to become `(league, app)`-keyed. **Extra-time grading diverges dangerously between apps** (PP counts ET toward player projections; UD grades on 90+stoppage and excludes ET) — the same cup-tie player grades differently per app. The **PP league id is per-competition**, so the registry row shape itself needs work. Shot/SOT definition edge cases (blocked shots count as shots but not SOT; crosses judged as passes are not shots) move 1-unit lines. And game state contaminates training data — trailing teams shoot more at lower quality, so unadjusted rates bake in past script luck.

**The model design, if it were built** (from the addendum, so it is not re-derived later):
- Minutes mixture `P(m) = p_start·f_start(m) + (1−p_start)·p_cameo·f_sub(m)`, discretized starters `{90:w1, 70:w2, 30:w3}` (rotation-prone ≈ .62/.28/.10; nailed ≈ .85/.12/.03), sub ≈ `{20:1}`; `P(over L) = Σ_bucket P(bucket)·count_survival(⌊L⌋, mu(m_bucket), c)` — **this is the general `prob_over_compound` marginalization the WNBA slice deferred**, and soccer is its first true consumer.
- Start-probability logistic (rolling start rate, rest days, congestion, prior full-90, rotation index, cup-vs-league, lineup-news flag).
- Recency-weighted per-90 rates (EWMA half-life ~5 matches) shrunk to **observed-role** positional baselines (`PSEUDO_APP ≈ 8–10` full-90 equivalents); positional shot per-90 priors: forward 2.5–3.5, AM/winger 1.5–2.5, CM 0.8–1.5, FB 0.4–0.9, CB 0.3–0.6.
- Game-state scaler **on shots/SOT/passes/tackles only, never goals/assists**: `clamp(exp(−k_gs·supremacy), 0.85, 1.15)`, `k_gs ≈ 0.12–0.18` (anchor: leading teams take ~5.1 fewer shots/90 while xG moves only ~0.2/90). Cap the combined possession+odds pass multiplier at ~1.25 (collinear).
- `mu_SOT = mu_shots · shrunk_sot_rate` (league ~0.33–0.35); Goals via `Binomial(shots, shrunk_conversion)`; GK Saves `= opp_SOT_proj − opp_goals_proj`, NB `c ≈ 1.2–1.35`; set-piece/penalty duty as an additive ceiling term (pen conversion 0.76 Understat confirmed).
- **Dispersion discipline:** most soccer shot overdispersion **is** the start/sub mixture — compound the mixture explicitly and keep within-start `c` near Poisson (~1.05–1.20). Fitting a single large marginal `c` *and* the mixture double-counts variance. Prior `c`: shots 1.25–1.40 marginal / ~1.05–1.15 conditional on a full start; SOT 1.10–1.20; tackles 1.10–1.25; saves 1.20–1.35; goals 1.0.
- Fantasy Score: Monte Carlo the correlated components (goal=10 dominates the right tail; normal approximations badly misprice it).

**Revisit soccer when any of these is true:** (a) a paid per-fixture player feed with **confirmed current-season coverage** is budgeted (API-Football Pro or Sportmonks) — this clears blockers 1–2; (b) the LOCAL-ONLY residential lane (`edge/data/dk_browser.py`'s Camoufox pattern) is extended to Sofascore/FotMob and the project accepts a local-only soccer slice; (c) Feed 1 grows a **second, near-kickoff scan pass**, which would clear blocker 3 for soccer *and* sharpen NFL's GATE 5 — a shared prerequisite worth noting. Blocker 4 (no Feed 2) is permanent unless a sharp book ships two-sided soccer player O/U.

**Cheapest useful soccer step available today, if the user wants one anyway:** a **narrow, ESPN-gradeable, reasoning-weighted** slice — shots / SOT / goals / saves only, `project` returning `None` (no numeric `mu`) and the skill reasoning off context alone. The v3.4 skill already has the "if `projection.mu` absent, skip the numeric anchor and reason from stats/context" fallback that was added for exactly this case. It would still need a per-competition registry row shape and a start-probability proxy, and it would still never feed Feed 2.
