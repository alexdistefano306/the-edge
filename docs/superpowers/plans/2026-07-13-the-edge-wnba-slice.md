# The Edge — WNBA Slice (Model + Feed-1 Foundation + Skill v3.4) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development to implement this plan task-by-task (one fresh subagent per task + two-stage review). Steps use checkbox (`- [ ]`) tracking.

**Goal:** Ship WNBA end-to-end through Feed 1 (the skill pipeline) — a per-player projection model producing real `mu`/`prob_over`, ranked and edge-priced like MLB — while building the reusable multi-sport foundation, and add the WNBA content to skill v3.4.

**Architecture:** Extend, don't rewrite. Introduce a per-league projector **registry** and turn `edge/scan.py` into a per-league loop (mirroring Feed 2's `ev_run_cli`); keep MLB output identical except an additive `league` key. New projectors use the dispersion-aware NB/Poisson survival already in `edge/lines.py`. WNBA's data adapter, projector, combo scorer, and auto-grading are new; the skill gains a `### WNBA` reasoning layer.

**Tech Stack:** Python 3.14 (`%LOCALAPPDATA%\Python\bin\python.exe`; bare `python` broken), pytest, ESPN site.api (datacenter-OK), existing `edge/*` modules. Skill = Markdown → `.skill` ZIP (manual re-upload by user).

**Spec:** `docs/superpowers/specs/2026-07-13-the-edge-wnba-model-multisport-foundation-design.md` — the authoritative source for all model math (priors, K, clamps, distributions). This plan references spec sections rather than re-transcribing values.

## Global Constraints

- **MLB byte-identical (top gate):** every foundation task must leave MLB `board.json`/`focus_set.json` output identical **except** the single additive `league:"mlb"` key. Guard with a regenerated golden fixture asserting the diff is exactly that key (spec §6).
- **No Feed 2 changes:** do not touch `edge/ev.py`/`ev_run_cli.py` or `lines.DISPERSION`'s flat shape (spec §3.3, §4.1.4).
- **Reversible:** each task (or coherent group) ships branch → PR → merge-commit. Foundation PRs merge before WNBA PRs.
- **Fail-soft-to-neutral + data_gaps:** every external lookup try/excepts to a neutral value and appends a `data_gaps` string (the existing `scan.make_enricher` contract).
- **CI hermeticity:** tests use trimmed real fixtures; no live network in CI. Live fetch paths are exercised locally only (the `dk_browser` precedent).
- **Model carries only backtested/shrunk/clamped multipliers;** narrative/motivation stays in the skill layer (spec §3.5).

---

## Phase F — Feed-1 multi-sport foundation

### Task F1: Per-league projector registry + delegate `edge/live.py`

**Files:**
- Create: `edge/projection/registry.py`
- Modify: `edge/live.py` (classify_prop/project_prop delegate to registry), `edge/board.py` (PROP_STAT_KEY sourced from registry)
- Test: `tests/test_projection_registry.py`, existing `tests/test_live.py` must still pass

**Interfaces:**
- Produces: `PROJECTORS: dict[str, Projector]`; `get_projector(league)->Projector|None`; `Projector` = `{classify(prop_type)->str, project(prop,stats)->{mu,prob_over,variance_class}|None, projectable: frozenset[str], stat_key: dict[str,str]}`. `PROJECTORS['mlb']` wraps today's `classify_prop`/`project_prop`/`PROP_STAT_KEY` with **no behavior change**.
- Consumes: existing `edge.projection.hitter`/`pitcher`.

- [ ] **Step 1:** Write failing test: `get_projector('mlb').project(prop, stats)` returns the same dict as today's `edge.live.project_prop(prop, stats)` for a Strikeouts and a Hits fixture; `get_projector('wnba')` is `None`.
- [ ] **Step 2:** Run it, confirm FAIL (no registry).
- [ ] **Step 3:** Implement `registry.py` with `PROJECTORS['mlb']`; refactor `live.classify_prop`/`project_prop` to delegate to `PROJECTORS['mlb']` (move the MLB set/branches behind it); source `board.PROP_STAT_KEY` from `PROJECTORS['mlb'].stat_key`.
- [ ] **Step 4:** Run `pytest tests/test_projection_registry.py tests/test_live.py tests/test_board.py -q`; expect PASS and MLB behavior unchanged.
- [ ] **Step 5:** Commit.

### Task F2: `scan.py` per-league loop + `league` field + delete stale DI path

**Files:**
- Modify: `edge/scan.py` (main → per-league loop gated on `get_projector(key)`; `_to_reasoning_packet` adds `league`), `edge/board.py` (`build_board_entry`/`board_envelope` add `league`), `edge/sources.py` (`normalize_prop` sets `league`; `dedupe_props`/`merge_boards` keys → `(league,player,prop_type,line,platform)`)
- Delete: `edge/pipeline.py`, `edge/packet.py`, `tests/test_pipeline.py`, `tests/test_packet.py`
- Test: new `tests/test_scan_golden_mlb.py` (golden), update `tests/test_board.py`/`tests/test_sources.py`

**Interfaces:**
- Consumes: `registry.get_projector` (F1).
- Produces: board entries + packets carrying `league`; `scan.main()` iterates `active_leagues()` filtered to leagues with a projector.

- [ ] **Step 1:** Capture the CURRENT MLB `board.json`/`focus_set.json` from a fixture slate as `tests/fixtures/golden/mlb_board_pre.json` (pre-change baseline).
- [ ] **Step 2:** Write failing golden test: run the MLB pipeline on the fixture, assert output equals baseline **plus exactly** `league:"mlb"` on each entry/packet (deep-diff asserts no other key changed).
- [ ] **Step 3:** Run, confirm FAIL.
- [ ] **Step 4:** Refactor `scan.main` into a per-league loop (MLB branch = today's enricher), thread `league` through board/packet/sources; delete `pipeline.py`/`packet.py` + their tests. Leave `edge/projection/baseline.py`.
- [ ] **Step 5:** Run `pytest tests/test_scan_golden_mlb.py tests/test_board.py tests/test_sources.py -q`; expect PASS (diff == the one key). Run full suite `pytest tests -q`; expect green (minus deleted tests).
- [ ] **Step 6:** Commit.

### Task F3: League-scope `intake.VARIANCE` + per-league calibration

**Files:**
- Modify: `edge/intake.py` (VARIANCE → `{league:{prop_type:...}}` + back-compat accessor), `edge/calibrator.py` (per-league featurize/weight-length), `edge/scan.py` (`load_calibration`/`apply_calibration` per-league; WNBA → `cal_p=None`)
- Test: `tests/test_intake.py`, `tests/test_calibrator.py`, `tests/test_calibration_per_league.py`

**Interfaces:**
- Produces: `variance_class(prop_type, league='mlb')`; per-league calibrator lookup; `apply_calibration(proj, prop_type, league)` sets `cal_p=None` when a league has no calibrator.
- Consumes: nothing new.

- [ ] **Step 1:** Failing tests: `variance_class('Hits')` (MLB default) unchanged; `variance_class('Points','wnba')` returns `'medium'` default; `apply_calibration` with `league='wnba'` leaves `cal_p=None`; MLB calibration path byte-identical.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement league-scoped VARIANCE + accessor; make calibrator per-league (drop the hard `len(w)==6` gate → per-league length); WNBA has no calibrator (raw prob_over ranking).
- [ ] **Step 4:** Run those tests + `tests/test_scan_golden_mlb.py`; expect PASS (MLB still byte-identical-plus-league).
- [ ] **Step 5:** Commit.

### Task F4: Unified league-scoped stat registry (grading) + training schema

**Files:**
- Modify: `edge/calib.py` (REALIZED already league-keyed — make it the single registry, composite-capable via existing `_wnba`/`_need`), `edge/backtest.py` (STAT_KEY → registry lookup, keep MLB behavior), `edge/dataset.py` (add `league` column; FEATURE_KEYS per-sport, None-fill), `edge/grade_run_cli.py` (STAT_MAP → registry)
- Test: `tests/test_backtest.py`, `tests/test_dataset.py`, `tests/test_calib.py`, `tests/test_grade_run_cli.py`

**Interfaces:**
- Produces: one `REALIZED[league][prop_type]->extractor` consumed by dispersion calib (already), training grading (`backtest`/`dataset`), and live grading stat-map (`grade_run_cli`). `training.sqlite` schema gains `league TEXT`.
- Consumes: `edge/data/mlb.py`, `edge/data/wnba.py` extractors.

- [ ] **Step 1:** Failing tests: `backtest.grade_row` for MLB unchanged when driven by the registry; a WNBA `Points`/`Pts+Rebs+Asts` row grades via the composite extractor; `dataset` writes a `league` column and MLB rows carry `'mlb'`.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Point `backtest.STAT_KEY` and `grade_run_cli.STAT_MAP` at the unified registry (MLB values preserved); add `league` to `training.sqlite`; per-sport FEATURE_KEYS.
- [ ] **Step 4:** Run the grading/dataset/calib tests + `test_scan_golden_mlb.py`; expect PASS.
- [ ] **Step 5:** Commit. **(End of foundation → PR #1: foundation, MLB byte-identical.)**

---

## Phase W — WNBA model

### Task W1: Expand `edge/data/wnba.py` (columns, season aggregation, starters, injuries, odds)

**Files:**
- Modify: `edge/data/wnba.py`
- Test: `tests/data/test_wnba.py` + fixtures `tests/fixtures/wnba/box_full.json`, `scoreboard_odds.json`, `injuries.json`

**Interfaces (Produces):**
- `parse_boxscore_stats` gains `minutes, steals, blocks, turnovers, personalFouls, starter` (+ existing points/rebounds/assists/threes).
- `season_to_date_rates(player, as_of_date)->{stat: {count, minutes_played, games}}` (iterate ESPN box scores across the season game list).
- `fetch_injuries(as_of_date)->{team: [{player, status, return_date}]}`.
- `fetch_game_lines(date)->{team: {implied_team_total, proj_margin}}` from scoreboard `competitions[].odds[]` (`spread`, `overUnder`).
- Keep DNP drop (no zero-fill); handle diacritics in the name join.

- [ ] **Step 1:** Failing tests against the fixtures: full stat parse incl. minutes; season aggregation sums across games and drops DNPs; odds extraction yields `implied_team_total = overUnder/2 − spread/2` and `proj_margin = spread`; injuries parse statuses.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement the fetchers/parsers.
- [ ] **Step 4:** Run `pytest tests/data/test_wnba.py -q`; expect PASS. (No live network.)
- [ ] **Step 5:** Commit.

### Task W2: `count.py` + `combo.py` (distribution + Monte-Carlo scorer)

**Files:**
- Create: `edge/projection/count.py`, `edge/projection/combo.py`
- Test: `tests/test_count.py`, `tests/test_combo.py`

**Interfaces (Produces):**
- `count.prob_over(line, mu, c=1.0)->float` — thin wrapper over `lines._count_survival` (Poisson if c≤1, NB else).
- `combo.simulate_over(line, components, formula, minutes_dist, c_by_stat, n=20000, seed)->float` — shared minutes draw → per-stat conditional draws (independent given minutes, spec §4.1.7) → linear `formula` per replicate → empirical P(over). Deterministic under `seed`.

- [ ] **Step 1:** Failing tests: `count.prob_over(4.5, 5.0, 1.0)` matches `lines._count_survival`; `count.prob_over` with c>1 uses NB; `combo.simulate_over` reproduces a hand-checkable simple case (e.g. PRA of three Poissons) within MC tolerance and is seed-deterministic.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `pytest tests/test_count.py tests/test_combo.py -q`; expect PASS.
- [ ] **Step 5:** Commit.

### Task W3: `edge/projection/wnba.py` + registration

**Files:**
- Create: `edge/projection/wnba.py`, `edge/projection/wnba_context.py` (league averages, shrink, clamps — mirror `context.py`)
- Modify: `edge/projection/registry.py` (add `PROJECTORS['wnba']`), `edge/intake.py` (`VARIANCE['wnba']`), `edge/lines.py` (`DISPERSION['wnba']` priors already present — confirm), `edge/calib.py` (`REALIZED['wnba']` extend to all v1 props)
- Test: `tests/test_projection_wnba.py`

**Interfaces (Produces):** `project_wnba_stat(...)->mu` and `wnba_prob_over(line, ...)->prob` per the exact math in **spec §4.2.2** (E[min] with blowout haircut, per-minute-rate shrink with the given priors/K, clamped env/DRtg/teammate-out multipliers, NB Points off 0.409 rate, Poisson reb/stl/blk/TO/PF, NB assists, NB/Poisson 3PM off 0.039, `combo` for PRA/P+R/P+A/R+A + PP Fantasy Score `1·pts+1.2·reb+1.5·ast+3·stl+3·blk−1·TO`). `PROJECTORS['wnba']` returns `{mu,prob_over,variance_class}`.

- [ ] **Step 1:** Failing tests: hand-compute `mu` for a known player/line (season rate + minutes + neutral multipliers) and assert `project_wnba_stat` matches; assert clamps bound the multipliers; assert Points uses NB and Fantasy Score routes through `combo`; assert missing-odds → neutral env/blowout + a `data_gaps` entry.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement model + context + registration.
- [ ] **Step 4:** Run `pytest tests/test_projection_wnba.py tests/test_projection_registry.py -q`; expect PASS.
- [ ] **Step 5:** Commit.

### Task W4: Wire WNBA into the scan loop + per-league focus quotas

**Files:**
- Modify: `edge/scan.py` (WNBA enricher branch: props + `season_to_date_rates` + `fetch_game_lines` + `fetch_injuries` → `PROJECTORS['wnba'].project`; per-league focus quotas), `edge/board.py` (quota-aware ranking if needed)
- Test: `tests/test_scan_wnba.py`, `tests/test_scan_golden_mlb.py` (must still pass)

**Interfaces:** WNBA slate → board entries with `league:"wnba"`, real `mu`/`prob_over`, `cal_p=None`; MLB rows unaffected; each active league gets its own `top_n` slice.

- [ ] **Step 1:** Failing test: on a WNBA fixture slate, `scan` produces WNBA board entries with populated projection + `league:"wnba"`; MLB golden still passes; focus set contains both leagues' quotas.
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement the WNBA enricher branch + quotas.
- [ ] **Step 4:** Run `pytest tests/test_scan_wnba.py tests/test_scan_golden_mlb.py -q`; expect PASS.
- [ ] **Step 5:** Commit.

### Task W5: WNBA auto-grading (live-pick settlement)

**Files:**
- Modify: `edge/grade_run_cli.py` (per-league fetch dispatch: `get_ungraded(sport)` + WNBA box-score fetch via `edge/data/wnba.py`), `edge/grade_run.py` if needed
- Test: `tests/test_grade_run_cli.py` (WNBA path)

**Interfaces:** `fetch_actual` resolves WNBA actuals via ESPN (player → game → box score → stat/composite via the unified registry); `get_ungraded("WNBA")` supported.

- [ ] **Step 1:** Failing test: a pending WNBA Airtable row fixture grades to Win/Loss/Push via the WNBA fetch path (mocked ESPN).
- [ ] **Step 2:** Run, confirm FAIL.
- [ ] **Step 3:** Implement per-league dispatch.
- [ ] **Step 4:** Run `pytest tests/test_grade_run_cli.py -q`; expect PASS.
- [ ] **Step 5:** Commit. **(End of WNBA model → PR #2: WNBA projector + data + auto-grade.)**

---

## Phase S — Skill v3.4 (WNBA layer)

### Task S1: Author skill v3.4 WNBA content

**Files:**
- Modify: `the-edge-SKILL-v3.0.md` (frontmatter `version: 3.4.0` + `sports:` add WNBA; `### WNBA` reasoning notes in the 3-part template; PRE-ANALYSIS Tier-3 WNBA rows; DATA SOURCES WNBA entries + query templates; WHAT THE EDGE KNOWS WNBA seeds; packet WNBA `matchup` sub-shape prose; Step-1c missing-`mu` fallback; VERSION HISTORY v3.4 entry, `Model Version = v3.4`)
- Test: n/a (prose) — a lint check that frontmatter parses and the `### WNBA` section exists.

- [ ] **Step 1:** Draft `### WNBA` from spec §4.3 + research WNBA catalog (KEEP/DISCARD verdicts → confidence tiers + situational factors with sources).
- [ ] **Step 2:** Add Tier-3 rows, DATA SOURCES, WHAT THE EDGE KNOWS seeds, packet shape prose, Step-1c fallback, frontmatter + VERSION HISTORY.
- [ ] **Step 3:** Self-review against the MLB section's structure for parallelism; commit.

### Task S2: Airtable enums + bundle + upload checklist

**Files:**
- Modify: `edge/app_enums.py` if it drives Airtable options (add WNBA Sport, WNBA prop-type strings, additive Key-Factors tags), else document the manual Airtable additions
- Create: `the-edge.skill` ZIP build + `docs/the-edge-v34-upload-checklist.md`

- [ ] **Step 1:** Add/confirm Airtable Sport `WNBA`, WNBA prop-type verbatim strings, additive Key-Factors tags (`teammate-out`, `minutes`, `blowout-spread`) — never rename existing.
- [ ] **Step 2:** Build the `the-edge.skill` ZIP (sole entry `the-edge/SKILL.md`) from the v3.4 `.md`; write the upload checklist (drag into Claude Desktop skill UI → confirm v3.4 banner).
- [ ] **Step 3:** Commit. **(→ PR #3: skill v3.4; then HUMAN re-uploads the ZIP.)**

---

## Self-Review (against spec)

- **Coverage:** F1-F4 = foundation (registry/scan/league-field/calibration/grading) ↔ spec §4.1; W1-W5 = data/model/wiring/grading ↔ spec §4.2; S1-S2 = skill ↔ spec §4.3. All spec §4 components map to a task.
- **Byte-identical:** F1-F4 each re-run `test_scan_golden_mlb.py`; the gate is asserted continuously, not just once.
- **Deferred items honored:** no general `prob_over_compound`, no conditional-dispersion mode, no `DISPERSION` scoping, no component Points sim (spec §3.1, §3.3, §4.1.7, §4.2.2).
- **Verification gates (spec §8):** teammate-out ships flat+clamped+flagged (W3); PP Fantasy Score settlement blocked on the human board-confirm (S-note / W5 grading gate); minutes look-ahead avoided (season-to-date rate is primary, no recency blend).
- **Type consistency:** `Projector` shape, `count.prob_over`, `combo.simulate_over`, `season_to_date_rates`, `fetch_game_lines` signatures are used consistently F1→W4.

## Execution Handoff

Three PRs, subagent-driven: **PR #1** foundation (F1-F4, MLB byte-identical) → **PR #2** WNBA model (W1-W5) → **PR #3** skill v3.4 (S1-S2) + human upload. Opus for F2/F4/W3 (refactor-risk + model math), Sonnet for F1/F3/W1/W2/W4/W5/S1/S2; Fable reviews between tasks and runs a pre-merge adversarial check on PR #1 (the byte-identical gate) and W3 (the model math).
