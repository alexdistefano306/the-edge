# The Edge — WNBA Projection Model + Feed‑1 Multi‑Sport Foundation + Skill v3.4 WNBA Layer

**Status:** design — awaiting user review
**Date:** 2026-07-13
**Program:** spec 2 (skill v3.4 multi‑sport) + spec 3 (per‑sport projection models), first vertical slice.
**Predecessors:** `docs/superpowers/specs/2026-07-11-the-edge-apps-crossapp-ev-design.md` (Feed 2 / cross‑app EV, shipped), `docs/research/2026-07-11-projection-predictors.md` + `docs/research/2026-07-12-projection-predictors-addendum.md` (predictor research).

---

## 1. Goal

Ship **WNBA end‑to‑end as one vertical slice** of The Edge's "focus tab": an algorithmic per‑player projection model (like the MLB model) whose calibrated line feeds the-edge skill's blind reasoning as a second layer. In doing so, build the **reusable multi‑sport foundation** for Feed 1 (the skill's `board.json → focus_set.json` pipeline) that LoL → CS2 → Soccer → Tennis will extend, and add the **WNBA content to skill v3.4**.

Success = a WNBA slate produces a `board.json`/`focus_set.json` with real `projection.mu`/`prob_over`/`cal_p` per WNBA prop, ranked and edge‑priced exactly as MLB is today, and the-edge skill v3.4 has a `### WNBA` reasoning section + packet shape it can reason over.

## 2. Background — the one bottleneck

The Edge has two pipelines:

- **Feed 2 (Market EV, `edge/ev.py` + `edge/ev_run_cli.py`)** — already multi‑sport: loops `edge.leagues.active_leagues()` and dispatches per league. **No change needed.**
- **Feed 1 (the skill pipeline: `edge/scan.py`, `board.py`, `packet.py`, `live.py`, `projection/*`)** — **100% MLB‑hardcoded.** There is no `league` field in the board/packet schema; `scan.py` *is* the MLB pipeline; `edge/projection/` contains only `hitter.py`/`pitcher.py`/`context.py` (pure Poisson via `edge.stats.poisson_prob_over`); `PROJECTABLE = {Strikeouts, Hits, Total Bases}`.

Both spec 2 and spec 3 bottleneck on making Feed 1 multi‑sport, so this slice builds that foundation once.

**Already sport‑agnostic (reuse unchanged):** `edge/board.py` `build_board`, `edge/prerank.py`, `edge/odds.py`. A new sport gets ranking/edge/EV for free if its projector returns `{mu, prob_over, cal_p?, variance_class}` and registers its prop‑type strings.

**Already exists, currently disconnected:** `edge/lines.py` implements dispersion‑aware Negative‑Binomial/Poisson/Normal survival (`_count_survival(k, mu, c)`) and carries WNBA entries in `DISPERSION` — but these are **conservative priors, NOT yet fitted** (only MLB values are fitted; WNBA calibration is gated on archive volume ~n≥50 and scheduled ~2026‑07‑25 per project memory), and the projection layer never calls this survival math (MLB projectors use pure Poisson). The research's "compound count engine" is largely *connecting and extending* this.

**Already exists for WNBA:** `edge/data/wnba.py` (ESPN site.api, datacenter‑OK, DNP‑grading solved) and `edge/calib.py` `REALIZED['wnba']`. The gap is: no `edge/projection/wnba.py`, no WNBA per‑player rate/gamelog fetcher, no per‑league dispatch.

## 3. Architecture decisions (locked with user, 2026‑07‑13)

1. **Distribution engine:** new projectors use `edge/lines.py`'s dispersion‑aware NB/Poisson (WNBA `c` priors exist; fitting is gated separately — see §8), **not** MLB's pure Poisson. A minimal `count.py` helper wraps `_count_survival`; the general **compound‑count engine** `P(over) = E_opportunity[P(count > line | opportunity)]` and the **conditional‑dispersion** calibration mode are **deferred to the first sport that needs opportunity marginalization (LoL/CS2)** — WNBA collapses opportunity to a point (E[min]) with dispersion carried by `c`, so building the general marginalization now would be an abstraction with no consumer.
2. **Dispatch:** a **per‑league projector registry** (mirrors `edge/leagues.py`); `edge/scan.py` becomes a **per‑league loop** gated on `get_projector(key) is not None` (NOT on `leagues.enabled`, which only means "Feed 2 sources props" — tennis is `enabled=True` today with no projector). The dormant `edge/pipeline.py`/`edge/packet.py` DI path is **deleted outright** (not folded): `packet.build_packet` is stale and actually *leaks* `prob_over` into `reasoning_view`, violating the post‑v3.0.1 blind contract — `scan._to_reasoning_packet` is already the correct producer. Delete `pipeline.py`, `packet.py`, and their tests; leave `edge/projection/baseline.py` (the dashboard reads `Baseline Lean` from an Airtable field, not this Python path, so it is unaffected).
3. **Grading:** the MLB‑only stat‑key sites (`grade_run_cli.STAT_MAP`, `backtest.STAT_KEY`, `board.PROP_STAT_KEY`, `calib.REALIZED`) unify into **one league‑scoped stat registry** with **composite‑extractor support** (WNBA PRA needs summing, like `calib._wnba`, not a single `stats.get`); `training.sqlite` gains a `league` column. **Live‑pick auto‑grading** (`grade_run_cli`) additionally needs a per‑league *fetch dispatch* — `get_ungraded(sport)` + an ESPN box‑score fetcher for WNBA (via `edge/data/wnba.py`), not just the stat‑key map — so WNBA Airtable picks actually settle. `intake.VARIANCE` becomes league‑scoped (Feed‑1 only, safe). **`lines.DISPERSION` league‑scoping is DEFERRED**: it is consumed flat by Feed 2 (`ev.py` → `translate_p_over`, no `league` arg) and by the calib monkeypatch/CLI merge, so scoping it now is a Feed‑2 change for zero benefit (MLB and WNBA prop‑type vocabularies are already disjoint — no collision until NBA is enabled). Revisit when NBA lands, with a Feed‑2 golden‑regression gate.
4. **Skill calibration tables** (confidence bands / Bet Status / Edge Score) stay **global** for v3.4; revisit per‑sport once graded data accrues.
5. **Model/skill division of labor:** the model carries only **backtested, shrunk, clamped** multipliers. Motivation, dead‑rubber tanking, lineup‑news whispers, revenge narratives live in the **skill reasoning layer** at pick time, never baked into `mu`.
6. **Licensing:** case‑by‑case; flagged per source when reached. WNBA uses only ESPN site.api (unaffected).

## 4. Component design

### 4.1 Feed‑1 multi‑sport foundation (reusable)

**4.1.1 Per‑league projector registry — `edge/projection/registry.py` (new).**
```
PROJECTORS: dict[league_key, Projector]
Projector = {
  "classify": callable(prop_type) -> role_str,          # replaces live.classify_prop
  "project":  callable(prop, stats) -> {mu, prob_over, variance_class} | None,
  "projectable": frozenset[str],                          # canonical prop_types this sport can numerically project
  "stat_key":  dict[prop_type, gamelog_stat_key],         # replaces board.PROP_STAT_KEY
}
get_projector(league_key) -> Projector | None
```
`edge/live.py`'s `classify_prop`/`project_prop` are refactored to delegate to `get_projector(league).classify/project`; the MLB implementation moves behind `PROJECTORS['mlb']` unchanged in behavior (byte‑identical MLB output is a test gate).

**4.1.2 `edge/scan.py` → per‑league loop.** `main()` iterates `active_leagues()` (or a passed subset), and per league selects its data fetcher + projector + stat‑key map, producing a board tagged with `league`. MLB's existing enrich chain becomes the `mlb` branch. Output: either one merged multi‑league `board.json` with a `league` field per entry, or per‑league board files — **decision: merged with a per‑entry `league` field** (simpler for the dashboard/skill; matches Feed 2's single multi‑league envelope).

**4.1.3 `league` field threaded through, from the adapters up:** `sources.normalize_prop` (and the PP/UD/board adapters) must **populate** `league` first — it sets none today — then `board.build_board_entry`/`board_envelope` and `scan._to_reasoning_packet` carry it, and `sources.dedupe_props`/`merge_boards` keys become `(league, player, prop_type, line, platform)`. Because MLB entries gain `league:"mlb"`, this is an **additive** change to MLB output — see the restated gate in §6.

**4.1.4 League‑scope `intake.VARIANCE` only:** `VARIANCE` becomes `{league: {prop_type: …}}` with a back‑compat accessor (MLB unchanged). `lines.DISPERSION` is **NOT** scoped this slice (deferred per §3.3 — Feed‑2 coupling, no collision today).

**4.1.5 Unified league‑scoped stat registry + per‑league fetch dispatch.** One registry `REALIZED[league][prop_type] -> extractor(stats) -> float|None` (composite‑capable) becomes the single source for dispersion calibration (already), training‑set grading (`backtest`/`dataset` — replaces `backtest.STAT_KEY`), and live‑pick grading (`grade_run_cli` — replaces `STAT_MAP`). `training.sqlite` gains `league TEXT`; `dataset.FEATURE_KEYS` becomes per‑sport (`None`‑fill for non‑MLB). Separately, `grade_run_cli.main()` gains a **per‑league fetch dispatch** (`get_ungraded(sport)` + a `data/<sport>` box‑score fetcher) so WNBA picks auto‑settle via ESPN; `board.PROP_STAT_KEY` moves into the projector registry (`Projector.stat_key`).

**4.1.6 Per‑league calibration (`cal_p`).** `edge/calibrator.py`'s `featurize` (5 features / 6 weights, three hardcoded MLB one‑hots) and `scan.load_calibration`'s `len(w)==6` gate are made **per‑league**: each league has its own calibrator + `calibration.json` (its own feature length). WNBA launches with **`cal_p=None` → ranks on raw `prob_over`** until WNBA graded data accrues; MLB keeps its existing calibrator byte‑identically. This removes the risk that generalizing `featurize` silently drops the MLB model.

**4.1.7 Minimal `count.py` + `combo.py`; general engine deferred.** `edge/projection/count.py` is a thin wrapper over `lines._count_survival` (Poisson/NB survival at a given `mu, c`) — the only distribution surface WNBA needs. `edge/projection/combo.py` is the Monte‑Carlo combo/fantasy scorer: shared minutes draw → per‑stat conditional draws → linear fantasy formula per replicate → empirical `P(over line)`, used for WNBA PRA/P+R/P+A/R+A + PP Fantasy Score. **v1 assumption stated explicitly:** stat draws are independent *given the minutes draw* (correlation is induced through shared minutes only); usage‑driven residual co‑movement (points/assists/TO at fixed minutes) is a documented v1 simplification that may understate combo tail variance — revisit with fitted residual correlations later. The general `prob_over_compound` marginalization and the conditional‑dispersion `calib` mode are **NOT built this slice** (no WNBA consumer; first needed by LoL/CS2).

### 4.2 WNBA projection model

**4.2.1 Data — substantially extend `edge/data/wnba.py` (this is a real adapter build, not a footnote).** Today `parse_boxscore_stats` yields only 4 stats (points/rebounds/assists/threes‑made) and discards attempts. Required additions:
- **Per‑game box‑score columns:** `minutes` (the top input), `steals`, `blocks`, `turnovers`, `personalFouls`, plus keep points/reb/ast/3PM. (Attempt splits FGA/3PA/FTA are **not** required for v1 — see the simplified Points model in §4.2.2 — deferred to the component‑sim enhancement.)
- **Season‑to‑date aggregation:** `wnba_day_stats(date)` returns one day only; add a per‑player season accumulator. **Source decision:** iterate ESPN box scores across the season‑to‑date game list (datacenter‑OK, no new dependency) as the v1 path; `stats.wnba.com` leaguedash is blocked; the sportsdataverse GitHub‑release path is a documented fallback only if per‑game iteration is too slow.
- **Starter/role flag** (from the box‑score `starter` field / DNP flags) for role priors + starter‑promotion.
- **Injuries fetcher** (ESPN `/injuries`: statuses + return dates) for teammate‑out detection.
- **Game‑line odds** (BLOCKER fix): extract **spread + total** from the ESPN scoreboard the module already fetches (`competitions[].odds[]` → `spread`, `overUnder`), yielding `implied_team_total` and `proj_margin`. This is the source for `env_mult`/blowout — it is **NOT** from Feed 2 (Feed 2 devigs player props only, not game lines).
- Keep DNP handling (drop, don't zero‑fill). Watch the documented **diacritics join‑miss** risk (e.g. "Justė Jocytė") when joining rates by lowercased name.

**4.2.2 Model — `edge/projection/wnba.py` (new).** Per the research v1 spec, with a **v1 simplification** for Points (see below):
```
E[min]      = shrink(season_mean_min_among_played) − min(3.5, 0.20·max(0, |proj_margin| − 10))
rate_stat   = (obs_count + prior_per_min·K_stat) / (minutes_played + K_stat)
mu_stat     = E[min] · rate_stat · Π(clamped multipliers, default 1.0)   # direct per-minute rate for ALL v1 props incl. Points
```
- **Per‑minute priors** (2023–25): points 0.409, rebounds 0.170, assists 0.101, 3PM 0.039, steals 0.036, blocks 0.020, turnovers 0.065; team‑avg 82.2.
- **Shrinkage K:** points 70, rebounds 47, assists 60, 3PM 69, stl/blk/TO 55–70. Expansion/first‑~10‑games: K × ~1.5.
- **Multipliers (all clamped):** `env_mult = (implied_team_total / 82.2)^α`, α 0.8–1.0 (points) / ~0.5 (reb/ast), clamp [0.85, 1.20]; opponent overall DRtg factor clamp [0.85, 1.18]; teammate‑out residual `×1.03` (cap ~1.06) **plus** the minutes re‑projection on starter promotion. `proj_margin` = pre‑game spread from the **ESPN scoreboard odds** (§4.2.1), not Feed 2. Both `env_mult` and the blowout haircut **gate on odds availability** and run neutral (1.0 / 0) when the ESPN slate has no odds yet. **No** separate pace term, **no** DvP, **no** home/away player feature (market total carries HCA).
- **Distributions (v1):** Points = **Negative Binomial off the direct 0.409 per‑minute rate** with fitted/prior `c` (the research's attempt‑level component sim — 2PA/3PA/FTA × binomial makes — is **deferred**: the substrate provides no attempt‑rate or make‑% priors, and attempts aren't in the v1 data pull). Rebounds = Poisson (mild NB with `c` preferred); Assists = NB; **3PM = NB/Poisson off the 0.039 made‑threes rate** (NOT Binomial(3PA,3P%) — 3PA unavailable in v1); Stl/Blk/TO/PF = Poisson (fouls truncated at 6); combos + Fantasy Score = jointly simulated on a shared minutes draw via `combo.py` (independent given minutes — §4.1.7).
- **PP Fantasy Score:** `1·pts + 1.2·reb + 1.5·ast + 3·stl + 3·blk − 1·TO`, OT included — **gated on a one‑time first‑party confirm of the live WNBA PP board before settlement‑grading** (see §8).
- **Future enhancement (post‑v1, documented not built):** attempt‑level component Points (`mu_pts = 2·mu_2PM + 3·mu_3PM + mu_FTM`) once attempt‑rate + make‑% priors are fitted and FGA/3PA/FTA are added to the data pull.

**4.2.3 Registration.** WNBA prop‑type strings added to: `REALIZED['wnba']` (extend existing), league‑scoped `intake.VARIANCE['wnba']`, `lines.DISPERSION['wnba']` (values already fitted where present; others = conservative priors pending calibration), and `PROJECTORS['wnba']` (`projectable`, `stat_key`). Canonical stat aliases already exist in `edge/sources.py`.

### 4.3 WNBA skill v3.4 layer (`the-edge-SKILL-v3.0.md` → v3.4, then rebundled)

- **Frontmatter/title/VERSION HISTORY:** `sports:` gains WNBA; version → `3.4.0`; a terse additive VERSION HISTORY entry; `Model Version = v3.4`.
- **SPORT‑SPECIFIC REASONING NOTES → add `### WNBA`** in the exact 3‑part template: highest‑confidence categories (points/PRA), lower‑confidence with quantified deltas (3PM/steals/blocks variance), WNBA situational factors (teammate‑out usage surge, blowout garbage time off the spread, expansion‑roster churn) each with its source — closing paragraph naming which `matchup` fields are pre‑fetched vs self‑sourced.
- **PRE‑ANALYSIS Tier‑3 rows + DATA SOURCES** entries for WNBA (ESPN site.api box/injuries; sportsdataverse), with literal search‑query templates.
- **WHAT THE EDGE KNOWS** seeded with WNBA cautions distilled from the research Tier‑3 (DvP refuted; foul trouble is dispersion‑only; home is in the total; 40‑min games mis‑scale NBA priors).
- **Packet `matchup`/`opponent_context`/`conditions` WNBA sub‑shape** documented, co‑designed with §4.2 (fields: E[min], role/starter, teammate‑out flag, implied_team_total, opp DRtg, proj_margin).
- **Airtable:** Sport singleSelect gains `WNBA`; Prop Type gains WNBA verbatim strings; Key Factors gains **additive** tags (`teammate-out`, `minutes`, `blowout-spread`) — never rename existing tags.
- **Step‑1c numerical sanity check** already has a `mu`; but the v3.4 text adds an explicit "if `projection.mu` absent, skip the numeric anchor and reason from stats/context" fallback (needed for CS2/LoL/soccer at their reasoning‑weighted launch).
- **Deploy (human):** I produce the updated `.md` + rebuilt `the-edge.skill` ZIP + a one‑line checklist; the user re‑uploads via Claude Desktop and confirms the pre‑flight banner. Committing the repo file ships nothing.

## 5. Data flow (WNBA, end‑to‑end)

`active_leagues()` (loop gated on `get_projector(key)`) → `wnba` cfg → `edge/data/wnba.py` (props from the WNBA board + per‑player season rates/minutes/starter/injuries + **game total/spread from the ESPN scoreboard odds**) → `PROJECTORS['wnba'].project` (§4.2 via `count.py`/`combo.py`) → `apply_calibration` (WNBA has no calibrator yet → `cal_p=None`, ranks on raw `prob_over`) → `board.build_board` (ranking/edge, sport‑agnostic) → merged `board.json`/`focus_set.json` with `league:"wnba"` per entry → skill v3.4 reasons blind → LINE REVEAL → verdict → Airtable (Sport=WNBA) → `grade_run_cli` auto‑settles via ESPN box scores.

**Ranking note (N2):** in the merged board, MLB rows rank on `cal_p` and WNBA rows on raw `prob_over` (no WNBA calibrator yet) — inconsistent signals competing for one `top_n`. v1 mitigation: **per‑league focus quotas** (each active league gets its own `top_n` slice) rather than one global pool, so the signals never compete directly.

## 6. Testing strategy (TDD, per task)

- **MLB regression is the top gate:** after the registry/scan refactor, MLB `board.json`/`focus_set.json` output must be **identical to pre‑refactor except for the single additive `league:"mlb"` key** on each entry/packet. The golden‑fixture test (mirroring Feed 2's `test_ev_rows_golden_unchanged`) regenerates the fixture once with that reviewed one‑key diff and then asserts the diff is *exactly* that key and nothing else — so any accidental change to MLB `mu`/`prob_over`/`cal_p`/ranking/packet shape fails the test.
- Pure unit tests for `count.prob_over_compound`, `combo` scorer (seeded RNG, deterministic), `wnba` model math against hand‑computed `mu` for a known player/line, league‑scoped dict accessors, unified grading extractors.
- WNBA projector tests use a **real trimmed ESPN fixture** (no live network in CI); the live fetch path is exercised only locally (like `dk_browser`).
- Dispersion: WNBA `c` fitted via `calib` on `REALIZED['wnba']` actuals (already possible); tests assert the fit path runs and produces provisional `c` at n≥50.

## 7. Reusability (how the next sports plug in)

`registry.py`, `count.py`, `combo.py`, the league‑scoped dicts, and the unified grading registry are the reusable surface. LoL/CS2 add a `PROJECTORS[key]` + a `data/<sport>.py` fetcher + `REALIZED[key]` extractors, reusing `count`/`combo`; Soccer/Tennis additionally contribute their **new opportunity generators** (minutes‑mixture; point‑Markov MC) as `opportunity_dist` producers into the same `count`/`combo` interfaces. No re‑refactor of `scan`/`board`/`live` after this slice.

## 8. Verification gates (WNBA)

- **Teammate‑out multiplier:** before trusting a flat `×1.03`, re‑run the with/without‑star split on 2026 ESPN `/injuries` data; if it scales with the departed star's usage, switch to a usage‑conditioned multiplier. Ship v1 with the flat multiplier **clamped** and flagged.
- **PP Fantasy Score:** confirm the live WNBA PP board formula first‑party before any Fantasy‑Score prop is settlement‑graded.
- **Minutes look‑ahead:** audit projected‑vs‑realized minutes in any recency/MAE forward test before committing `season_weight ≥ 0.80` (v1 uses cumulative season‑to‑date rate as primary).

## 9. Out of scope (this slice)

LoL/CS2/soccer/tennis models and skill content (subsequent slices); paid data sources (API‑Football, api‑tennis.com); the conditional‑dispersion mode beyond scaffolding; any change to Feed 2/Feed 3; dashboard UI changes beyond consuming the new `league` field.

## 10. Deliverables

1. **Code PR(s)** (reversible, branch → PR → merge): foundation refactor (MLB byte‑identical) → WNBA data/model/registration → tests.
2. **Skill artifact:** updated `the-edge-SKILL-v3.0.md` (v3.4) + rebuilt `the-edge.skill` ZIP + upload checklist (user deploys).
3. **Airtable enum additions** (WNBA Sport + prop types + Key‑Factors tags) — via the `edge/app_enums` path or user confirmation.

## 11. Red‑team resolutions (Opus pre‑mortem, 2026‑07‑13)

This spec was revised after an adversarial review against the live code. Resolutions:
- **BLOCKER‑1** (byte‑identical vs `league` field): gate restated in §6 as "identical except the additive `league` key."
- **BLOCKER‑2** (no game total/spread source): §4.2.1 scopes ESPN scoreboard odds extraction; §4.2.2/§5 re‑attribute the source away from Feed 2 and gate `env_mult`/blowout on odds availability.
- **MAJOR‑1** (calibrator MLB‑hardcoded): §4.1.6 makes calibration per‑league; WNBA ranks on raw `prob_over` (`cal_p=None`) until graded data accrues; MLB calibrator untouched.
- **MAJOR‑2** (DISPERSION scoping touches Feed 2): §3.3/§4.1.4 **defer** `lines.DISPERSION` scoping until NBA lands (no collision today); only `intake.VARIANCE` is scoped.
- **MAJOR‑3** (WNBA live‑pick grading): §4.1.5 scopes a per‑league fetch dispatch in `grade_run_cli` (WNBA via ESPN) so picks auto‑settle.
- **MAJOR‑4** (data layer under‑scoped): §4.2.1 expands to an explicit column inventory + season aggregation source + injuries + odds + diacritics risk.
- **MAJOR‑5** (component points un‑feedable): §4.2.2 **simplifies v1 Points to a direct 0.409 per‑minute NB rate** and 3PM to a direct made‑threes rate; attempt‑level component sim deferred.
- **MAJOR‑6** (WNBA `c` "already fitted"): corrected in §2/§3 to "priors, not yet fitted."
- **MINORs:** scan loop gated on `get_projector` presence not `enabled` (§4.1.2); `pipeline.py`/`packet.py` **deleted** not folded, `baseline.py` left (§3.2); `league` populated at adapters before dedupe (§4.1.3); combo scorer "independent given minutes" v1 assumption stated (§4.1.7); per‑league focus quotas for the merged board (§5); `board.PROP_STAT_KEY` + `backtest.STAT_KEY` migrated into the unified registry with composite support (§4.1.5).
