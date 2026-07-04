# The Edge — Matchup Ingestors Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ingest platoon splits, lineup slots, rest/workload, and opposing-bullpen quality into the nightly scan so the blind skill analyzes pre-assembled matchup facts (new `matchup` packet block); apply the two statistically grounded effects (platoon rate, lineup-slot expected PA) to the numeric model; bump the skill to v3.2; filter the Eval tab to v3+ picks.

**Architecture:** Follows the codebase's strict pattern: pure parsers/derivations in `edge/data/mlb.py` + factor math in `edge/projection/context.py` (all fixture-tested), thin live fetchers (untested, fail-soft at call sites), wiring in `edge/scan.py`'s enricher with per-run caches and `data_gaps` on every miss. The `matchup` block rides the existing board → blind-export/focus-packet path. `project_prop` already accepts `platoon_mult` and `expected_pa` with neutral defaults (`edge/live.py:41-48`) — integration is just computing real values in the enricher.

**Tech Stack:** Python 3.12 / pytest / requests / MLB StatsAPI · TypeScript 5.5 / Vitest · Claude Desktop skill bundle (ZIP via Python zipfile).

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-03-the-edge-matchup-ingestors-design.md`.
- Every ingestor is **fail-soft**: a fetch failure records a `data_gaps` entry (`platoon`, `lineup_unposted`, `bullpen`; workload derives from existing data and can't fail) and leaves factors neutral (1.0 / 4.3). The scan must never crash because one lookup missed.
- Model math changes ONLY: hitter `platoon_mult` (shrunk vs-hand rate vs base rate, clamped 0.80–1.25, `PSEUDO_PA_PLATOON = 60`) and hitter `expected_pa` by lineup slot (`{1:4.7, 2:4.6, 3:4.5, 4:4.4, 5:4.3, 6:4.2, 7:4.0, 8:3.9, 9:3.7}`, default 4.3). Rest/workload and bullpen are packet-only.
- The `matchup` block is line-free by construction — extend the blind-export leak tests, never weaken them.
- Skill: filename stays `the-edge-SKILL-v3.0.md`; ALL identifying version fields bump to v3.2 (frontmatter, header/footer banners, `Model Version` logging value) — PR #19's lesson. Bundle rebuilt with Python `zipfile` (forward-slash entry `the-edge/SKILL.md`) — PR #18's lesson. User uploads + confirms banner (manual).
- Eval: `summarizeEval` counts only picks whose `Model Version` starts with `"v3"`; the 38 pre-v3 April rows stay in Airtable untouched.
- Commands from repo root; Windows shell (`cd dashboard` then command). Tests: `python -m pytest tests/ -q` · `cd dashboard` + `npx vitest run` + `npx tsc --noEmit`.
- Conventional commits, no `Co-Authored-By`. Merge ≠ live: dashboard deploy is `cd dashboard && npx vercel --prod --yes` with explicit per-session OK (final task).
- PR-1 = Tasks 1–7 (branch `feat/matchup-ingestors`), PR-2 = Tasks 8–9 (branch `feat/eval-v3-skill-v3-2`), Task 10 = verify + deploy.

---

### Task 1: Pure parsers — person handedness + platoon splits

**Files:**
- Modify: `edge/data/mlb.py` (add to the "pure parsers" section, after `parse_game_weather`)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `parse_person_hand(people_json) -> {"pitch": "L"|"R"|None, "bat": "L"|"R"|"S"|None}`; `parse_platoon_splits(stats_json, group="hitting") -> {"vl": {...}, "vr": {...}}` — hitting sides carry `{pa, hits_per_pa, tb_per_pa}`, pitching sides `{bf, k_pct}`; missing sides omitted. Tolerates both `split.code` and `sitCode` payload styles (StatsAPI varies).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/matchup-ingestors
```

Append to `tests/data/test_mlb.py`:

```python
from edge.data.mlb import parse_person_hand, parse_platoon_splits


def test_parse_person_hand_reads_pitch_and_bat_sides():
    j = {"people": [{"pitchHand": {"code": "L"}, "batSide": {"code": "R"}}]}
    assert parse_person_hand(j) == {"pitch": "L", "bat": "R"}


def test_parse_person_hand_tolerates_missing():
    assert parse_person_hand({"people": [{}]}) == {"pitch": None, "bat": None}
    assert parse_person_hand({}) == {"pitch": None, "bat": None}


def _platoon_payload(code_key="split"):
    def entry(code, stat):
        e = {"stat": stat}
        if code_key == "split":
            e["split"] = {"code": code}
        else:
            e["sitCode"] = code
        return e
    return {"stats": [{"splits": [
        entry("vl", {"plateAppearances": 120, "hits": 36, "totalBases": 60}),
        entry("vr", {"plateAppearances": 300, "hits": 66, "totalBases": 105}),
    ]}]}


def test_parse_platoon_splits_hitting_rates():
    out = parse_platoon_splits(_platoon_payload())
    assert out["vl"] == {"pa": 120, "hits_per_pa": 0.3, "tb_per_pa": 0.5}
    assert out["vr"]["pa"] == 300
    assert abs(out["vr"]["hits_per_pa"] - 0.22) < 1e-9


def test_parse_platoon_splits_tolerates_sitcode_key_style():
    out = parse_platoon_splits(_platoon_payload(code_key="sitCode"))
    assert out["vl"]["pa"] == 120


def test_parse_platoon_splits_pitching_group():
    j = {"stats": [{"splits": [
        {"split": {"code": "vl"}, "stat": {"battersFaced": 200, "strikeOuts": 50}},
    ]}]}
    out = parse_platoon_splits(j, group="pitching")
    assert out["vl"] == {"bf": 200, "k_pct": 0.25}
    assert "vr" not in out
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q`
Expected: FAIL — `ImportError: cannot import name 'parse_person_hand'`.

- [ ] **Step 3: Implement in `edge/data/mlb.py`** (after `parse_game_weather`)

```python
def parse_person_hand(people_json):
    """people/{id} payload -> throwing/batting sides. None when absent."""
    people = people_json.get("people") or [{}]
    p = people[0] if people else {}
    return {"pitch": (p.get("pitchHand") or {}).get("code") or None,
            "bat": (p.get("batSide") or {}).get("code") or None}


def parse_platoon_splits(stats_json, group="hitting"):
    """A statSplits payload (sitCodes vl,vr) -> per-side rates. Hitting sides carry
    {pa, hits_per_pa, tb_per_pa}; pitching sides {bf, k_pct}. Sides missing from the
    payload are omitted. Tolerates split.code and sitCode key styles."""
    out = {}
    for s in _splits(stats_json):
        code = str((s.get("split") or {}).get("code") or s.get("sitCode") or "").lower()
        if code not in ("vl", "vr"):
            continue
        st = s.get("stat", {})
        if group == "hitting":
            pa = st.get("plateAppearances", 0)
            out[code] = {"pa": pa,
                         "hits_per_pa": (st.get("hits", 0) / pa) if pa else 0.0,
                         "tb_per_pa": (st.get("totalBases", 0) / pa) if pa else 0.0}
        else:
            bf = st.get("battersFaced", 0)
            out[code] = {"bf": bf,
                         "k_pct": (st.get("strikeOuts", 0) / bf) if bf else 0.0}
    return out
```

- [ ] **Step 4: Run to verify pass**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(matchup): parse person handedness + vl/vr platoon splits"
```

---

### Task 2: Pure parsers — lineup slots (by side) + team relief aggregate

**Files:**
- Modify: `edge/data/mlb.py` (append parsers)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `parse_lineup_slots(boxscore_json) -> {player_id: slot 1-9}` (both teams flattened; empty until lineups post); `parse_lineup_sides(boxscore_json) -> {team_name_lower: [player_ids in batting order]}`; `parse_team_relief(stats_json) -> {"k_pct", "era", "ip"} | {}` from a team pitching statSplits payload with sitCode `rp`.
- Boxscore shape: `teams.{home|away}.battingOrder` = list of player-id ints (posted lineups only); `teams.{side}.team.name` = team name.

- [ ] **Step 1: Write the failing tests** (append to `tests/data/test_mlb.py`)

```python
from edge.data.mlb import parse_lineup_slots, parse_lineup_sides, parse_team_relief

BOX = {"teams": {
    "home": {"team": {"name": "Detroit Tigers"}, "battingOrder": [111, 222, 333]},
    "away": {"team": {"name": "Cleveland Guardians"}, "battingOrder": [444, 555]},
}}


def test_parse_lineup_slots_maps_pid_to_slot():
    slots = parse_lineup_slots(BOX)
    assert slots[111] == 1 and slots[333] == 3 and slots[444] == 1


def test_parse_lineup_slots_empty_before_lineups_post():
    assert parse_lineup_slots({"teams": {"home": {"battingOrder": []}, "away": {}}}) == {}


def test_parse_lineup_sides_keyed_by_team_name():
    sides = parse_lineup_sides(BOX)
    assert sides["detroit tigers"] == [111, 222, 333]
    assert sides["cleveland guardians"] == [444, 555]


def test_parse_team_relief_reads_rp_split():
    j = {"stats": [{"splits": [
        {"split": {"code": "rp"}, "stat": {"battersFaced": 2000, "strikeOuts": 520,
                                           "era": "3.98", "inningsPitched": "450.1"}},
    ]}]}
    out = parse_team_relief(j)
    assert abs(out["k_pct"] - 0.26) < 1e-9
    assert out["era"] == 3.98
    assert abs(out["ip"] - 450.333) < 0.01


def test_parse_team_relief_empty_when_no_rp_split():
    assert parse_team_relief({"stats": [{"splits": []}]}) == {}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q` — FAIL (imports).

- [ ] **Step 3: Implement in `edge/data/mlb.py`**

```python
def parse_lineup_slots(boxscore_json):
    """Boxscore -> {player_id: batting slot 1-9}, both teams flattened.
    battingOrder is empty until lineups post (~1-4h pre-game)."""
    slots = {}
    for side in (boxscore_json.get("teams") or {}).values():
        for i, pid in enumerate(side.get("battingOrder") or [], start=1):
            if i <= 9:
                slots[pid] = i
    return slots


def parse_lineup_sides(boxscore_json):
    """Boxscore -> {team name (lowercased): [player_ids in batting order]}."""
    sides = {}
    for side in (boxscore_json.get("teams") or {}).values():
        name = str(((side.get("team") or {}).get("name")) or "").lower()
        order = side.get("battingOrder") or []
        if name and order:
            sides[name] = list(order)
    return sides


def parse_team_relief(stats_json):
    """Team pitching statSplits (sitCode rp) -> bullpen aggregate {'k_pct','era','ip'},
    or {} when the payload has no relief split."""
    for s in _splits(stats_json):
        code = str((s.get("split") or {}).get("code") or s.get("sitCode") or "").lower()
        if code != "rp":
            continue
        st = s.get("stat", {})
        out = {}
        bf = st.get("battersFaced", 0)
        if bf:
            out["k_pct"] = st.get("strikeOuts", 0) / bf
        era = _to_float(st.get("era"))
        if era is not None:
            out["era"] = era
        if st.get("inningsPitched") is not None:
            out["ip"] = _ip_to_float(st["inningsPitched"])
        return out
    return {}
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(matchup): parse posted lineup slots/sides + team bullpen aggregate"
```

---

### Task 3: Pure workload derivations (zero new API calls)

**Files:**
- Modify: `edge/data/mlb.py` (append)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `pitcher_workload(splits, today) -> {"days_rest": int|None, "last_pitch_count": int|None}` (splits are newest-first gamelog splits, `today` is `"YYYY-MM-DD"`); `hitter_workload(splits, today, window=7) -> {"games_last_7": int|None}`.

- [ ] **Step 1: Write the failing tests** (append to `tests/data/test_mlb.py`)

```python
from edge.data.mlb import pitcher_workload, hitter_workload


def _g(date, **stat):
    return {"date": date, "stat": stat}


def test_pitcher_workload_days_rest_and_last_pitches():
    splits = [_g("2026-06-28", numberOfPitches=104), _g("2026-06-22", numberOfPitches=88)]
    out = pitcher_workload(splits, "2026-07-03")
    assert out == {"days_rest": 5, "last_pitch_count": 104}


def test_pitcher_workload_none_when_no_dated_games():
    assert pitcher_workload([], "2026-07-03") == {"days_rest": None, "last_pitch_count": None}
    assert pitcher_workload([{"stat": {}}], "2026-07-03")["days_rest"] is None


def test_hitter_workload_counts_last_7_days():
    splits = [_g("2026-07-02"), _g("2026-07-01"), _g("2026-06-29"), _g("2026-06-20")]
    assert hitter_workload(splits, "2026-07-03") == {"games_last_7": 3}


def test_hitter_workload_none_on_bad_today():
    assert hitter_workload([_g("2026-07-02")], "junk") == {"games_last_7": None}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q` — FAIL (imports).

- [ ] **Step 3: Implement in `edge/data/mlb.py`**

```python
def pitcher_workload(splits, today):
    """Newest-first gamelog splits -> rest/workload context. days_rest counts from the
    most recent dated appearance to `today` (YYYY-MM-DD). Derivable from data the scan
    already fetched — costs no API calls."""
    from datetime import date
    for s in splits:
        d = s.get("date")
        if not d:
            continue
        try:
            days = (date.fromisoformat(str(today)) - date.fromisoformat(d)).days
        except ValueError:
            continue
        return {"days_rest": days, "last_pitch_count": s.get("stat", {}).get("numberOfPitches")}
    return {"days_rest": None, "last_pitch_count": None}


def hitter_workload(splits, today, window=7):
    """Games played in the last `window` days — fatigue context for hitter props."""
    from datetime import date, timedelta
    try:
        cutoff = date.fromisoformat(str(today)) - timedelta(days=window)
    except ValueError:
        return {"games_last_7": None}
    n = 0
    for s in splits:
        d = s.get("date")
        try:
            if d and date.fromisoformat(d) >= cutoff:
                n += 1
        except ValueError:
            continue
    return {"games_last_7": n}
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(matchup): rest/workload derivations from existing gamelogs"
```

---

### Task 4: Factor math — `platoon_factor` + expected PA by slot

**Files:**
- Modify: `edge/projection/context.py` (append)
- Test: `tests/projection/test_context.py` (append)

**Interfaces:**
- Consumes: existing `shrink(observed, n, prior, pseudo)` and `_clamp(x, lo=0.80, hi=1.25)` in the same file.
- Produces: `PSEUDO_PA_PLATOON = 60`; `platoon_factor(vs_rate, vs_n, base_rate, pseudo=PSEUDO_PA_PLATOON) -> float` (1.0 on any missing input; otherwise clamped ratio of the shrunk vs-hand rate to the base rate); `EXPECTED_PA_BY_SLOT: dict`, `DEFAULT_EXPECTED_PA = 4.3`, `expected_pa_for_slot(slot) -> float`.

- [ ] **Step 1: Write the failing tests** (append to `tests/projection/test_context.py`)

```python
from edge.projection.context import platoon_factor, expected_pa_for_slot


def test_platoon_factor_shrinks_toward_base_then_ratios():
    # vs-hand 0.30 over 120 PA, base 0.25, pseudo 60:
    # shrunk = (0.30*120 + 0.25*60) / 180 = 0.28333; factor = 0.28333/0.25 = 1.1333
    assert abs(platoon_factor(0.30, 120, 0.25) - 1.1333) < 1e-3


def test_platoon_factor_clamped_and_neutral_on_missing():
    assert platoon_factor(0.60, 5000, 0.20) == 1.25   # clamp ceiling
    assert platoon_factor(0.05, 5000, 0.30) == 0.80   # clamp floor
    assert platoon_factor(None, 120, 0.25) == 1.0
    assert platoon_factor(0.30, 0, 0.25) == 1.0
    assert platoon_factor(0.30, 120, 0.0) == 1.0


def test_expected_pa_for_slot_table_and_default():
    assert expected_pa_for_slot(1) == 4.7
    assert expected_pa_for_slot(9) == 3.7
    assert expected_pa_for_slot(None) == 4.3
    assert expected_pa_for_slot(12) == 4.3
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/projection/test_context.py -q` — FAIL (imports).

- [ ] **Step 3: Implement in `edge/projection/context.py`** (append)

```python
# --- platoon + lineup-slot context (matchup ingestors) -----------------------
PSEUDO_PA_PLATOON = 60   # platoon splits are noisier than overall rates; regress harder


def platoon_factor(vs_rate, vs_n, base_rate, pseudo=PSEUDO_PA_PLATOON):
    """Multiplier for a hitter's rate given the opposing starter's hand: the vs-hand
    split shrunk toward the player's base rate by split sample size, then expressed
    relative to base and clamped. 1.0 (neutral) on any missing input."""
    if not base_rate or vs_rate is None or not vs_n:
        return 1.0
    return _clamp(shrink(vs_rate, vs_n, base_rate, pseudo) / base_rate)


# Slot -> expected plate appearances (league-typical, 2020s run environments).
EXPECTED_PA_BY_SLOT = {1: 4.7, 2: 4.6, 3: 4.5, 4: 4.4, 5: 4.3, 6: 4.2, 7: 4.0, 8: 3.9, 9: 3.7}
DEFAULT_EXPECTED_PA = 4.3


def expected_pa_for_slot(slot):
    """Expected PA for a posted lineup slot; the historical default when unposted."""
    return EXPECTED_PA_BY_SLOT.get(slot, DEFAULT_EXPECTED_PA)
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/projection/ -q` — ALL PASS.

```bash
git add edge/projection/context.py tests/projection/test_context.py
git commit -m "feat(matchup): platoon factor (shrunk, clamped) + expected PA by lineup slot"
```

---

### Task 5: Thin live fetchers

**Files:**
- Modify: `edge/data/mlb.py` (append to the "live fetchers" section)
- Test: none (matches the file's convention — pure parsers are tested, thin fetchers are smoke-tested manually; every call site is fail-soft)

**Interfaces:**
- Produces: `fetch_person_hand(player_id)`, `fetch_platoon_splits(player_id, season, group="hitting")`, `fetch_lineup_slots(game_pk)`, `fetch_lineup_sides(game_pk)`, `fetch_team_relief(team_id, season)` — each returns its parser's shape.

- [ ] **Step 1: Implement** (append to `edge/data/mlb.py`)

```python
# ---- matchup-ingestor live fetchers (smoke-tested manually) -----------------


def fetch_person_hand(player_id):
    r = requests.get(f"{BASE}/people/{player_id}", timeout=TIMEOUT)
    r.raise_for_status()
    return parse_person_hand(r.json())


def fetch_platoon_splits(player_id, season, group="hitting"):
    r = requests.get(f"{BASE}/people/{player_id}/stats",
                     params={"stats": "statSplits", "group": group,
                             "sitCodes": "vl,vr", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_platoon_splits(r.json(), group=group)


def fetch_lineup_slots(game_pk):
    return parse_lineup_slots(fetch_boxscore(game_pk))


def fetch_lineup_sides(game_pk):
    return parse_lineup_sides(fetch_boxscore(game_pk))


def fetch_team_relief(team_id, season):
    r = requests.get(f"{BASE}/teams/{team_id}/stats",
                     params={"stats": "statSplits", "group": "pitching",
                             "sitCodes": "rp", "season": season}, timeout=TIMEOUT)
    r.raise_for_status()
    return parse_team_relief(r.json())
```

- [ ] **Step 2: Live smoke check** (network required; skip only if offline and note it)

Run: `python -c "from edge.data.mlb import fetch_platoon_splits; import json; print(json.dumps(fetch_platoon_splits(543037, 2026), indent=1))"` (543037 = Gerrit Cole; any active player id works — grab one from a current board.json if this one 404s).
Expected: a dict with `vl`/`vr` keys. **If `statSplits`/`sitCodes` returns empty in practice:** the parsers tolerate it (empty dict → `platoon` data gap downstream) — note the finding in the PR body and continue; do NOT invent a different endpoint.

- [ ] **Step 3: Commit**

```bash
git add edge/data/mlb.py
git commit -m "feat(matchup): live fetchers for handedness, platoon splits, lineups, bullpen"
```

---

### Task 6: Scan enricher wiring — the `matchup` block + model integration

**Files:**
- Modify: `edge/scan.py` (imports, caches in `make_enricher`, hitter + pitcher branches)
- Test: `tests/test_scan.py` (append — tests a new pure helper + the packet)

**Interfaces:**
- Consumes: Tasks 1–5 fetchers/parsers; `platoon_factor`, `expected_pa_for_slot`, `DEFAULT_EXPECTED_PA` (Task 4); existing caches/gaps pattern in `make_enricher`.
- Produces: enriched dict gains `"matchup"` (dict) alongside `opponent_context`/`conditions`. Hitter `stats` gains real `platoon_mult` + `expected_pa` (consumed by `project_prop`'s existing hooks); hitter `inputs` gains `platoon_mult`, `expected_pa`, `expected_pa_source` (`"lineup_slot"` / `"default"`). New pure helper `hitter_platoon(platoon, opp_hand, rate_key, base_rate)` returns `(mult, matchup_platoon_block_or_None)` so the arithmetic is unit-testable without the enricher.
- Matchup shapes (spec Part 1): hitter `{platoon: {opp_starter_hand, vs_hand: {pa, rate}, overall: {pa, rate}, factor_applied} | absent, lineup: {slot, posted}, workload: {games_last_7}, opp_bullpen: {k_pct, era, ip} | absent}`; pitcher `{platoon: {k_pct_vs_lhb, k_pct_vs_rhb, opp_lineup_hand_mix: {L,R,S} | None} | absent, workload: {days_rest, last_pitch_count}}`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_scan.py`)

```python
from edge.scan import hitter_platoon


def test_hitter_platoon_computes_factor_and_block():
    platoon = {"vl": {"pa": 120, "hits_per_pa": 0.30, "tb_per_pa": 0.50}}
    mult, block = hitter_platoon(platoon, "L", "hits_per_pa", 0.25)
    assert abs(mult - 1.1333) < 1e-3
    assert block["opp_starter_hand"] == "L"
    assert block["vs_hand"] == {"pa": 120, "rate": 0.3}
    assert block["overall"]["rate"] == 0.25
    assert abs(block["factor_applied"] - round(mult, 3)) < 1e-9


def test_hitter_platoon_neutral_when_hand_or_split_missing():
    assert hitter_platoon({}, "L", "hits_per_pa", 0.25) == (1.0, None)
    assert hitter_platoon({"vl": {"pa": 120, "hits_per_pa": 0.3}}, None, "hits_per_pa", 0.25) == (1.0, None)


def test_reasoning_packet_carries_matchup():
    entry = _entry()          # the existing fixture helper in this file
    entry["matchup"] = {"lineup": {"slot": 2, "posted": True}}
    pkt = _to_reasoning_packet(entry)
    assert pkt["reasoning_view"]["matchup"] == {"lineup": {"slot": 2, "posted": True}}
```

(If `_entry()` doesn't already include a `matchup` key, add `"matchup": None` to its dict so `_to_reasoning_packet` can read it.)

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_scan.py -q` — FAIL (`hitter_platoon` not importable).

- [ ] **Step 3: Implement in `edge/scan.py`**

Add imports (extend the existing `from edge.data.mlb import (...)` and context imports):

```python
from edge.data.mlb import (
    # ... existing names ...
    fetch_person_hand, fetch_platoon_splits, fetch_lineup_slots, fetch_lineup_sides,
    fetch_team_relief, pitcher_workload, hitter_workload,
)
from edge.projection.context import (
    # ... existing names ...
    platoon_factor, expected_pa_for_slot, DEFAULT_EXPECTED_PA,
)
```

Add the module-level pure helper (near `_to_reasoning_packet`):

```python
def hitter_platoon(platoon, opp_hand, rate_key, base_rate):
    """(vl/vr splits, opposing starter hand, rate key, base rate) -> (multiplier,
    matchup block). Neutral (1.0, None) when the hand or split is unknown."""
    if opp_hand not in ("L", "R") or not platoon:
        return 1.0, None
    side = platoon.get("vl" if opp_hand == "L" else "vr") or {}
    mult = platoon_factor(side.get(rate_key), side.get("pa"), base_rate)
    block = {"opp_starter_hand": opp_hand,
             "vs_hand": {"pa": side.get("pa"), "rate": round(side.get(rate_key) or 0.0, 4)},
             "overall": {"rate": round(base_rate, 4)},
             "factor_applied": round(mult, 3)}
    return mult, block
```

In `make_enricher`, add caches beside the existing ones and cached accessors beside `_team_k_obp`/`_starter_baa`/`_weather` (same fail-soft shape):

```python
    platoon_cache, hand_cache, lineup_cache, sides_cache, relief_cache = {}, {}, {}, {}, {}

    def _platoon(pid, group):
        key = (pid, group)
        if key not in platoon_cache:
            platoon_cache[key] = {}
            try:
                platoon_cache[key] = fetch_platoon_splits(pid, season, group=group)
            except Exception:
                pass
        return platoon_cache[key]

    def _hand(pid):
        if not pid:
            return {}
        if pid not in hand_cache:
            hand_cache[pid] = {}
            try:
                hand_cache[pid] = fetch_person_hand(pid)
            except Exception:
                pass
        return hand_cache[pid]

    def _lineup(game_pk):
        if not game_pk:
            return {}
        if game_pk not in lineup_cache:
            lineup_cache[game_pk] = {}
            try:
                lineup_cache[game_pk] = fetch_lineup_slots(game_pk)
            except Exception:
                pass
        return lineup_cache[game_pk]

    def _lineup_sides(game_pk):
        if not game_pk:
            return {}
        if game_pk not in sides_cache:
            sides_cache[game_pk] = {}
            try:
                sides_cache[game_pk] = fetch_lineup_sides(game_pk)
            except Exception:
                pass
        return sides_cache[game_pk]

    def _relief(team_name):
        if not team_name:
            return {}
        key = team_name.lower()
        if key not in relief_cache:
            relief_cache[key] = {}
            try:
                if key not in team_id_cache:
                    team_id_cache[key] = fetch_team_id(team_name)
                if team_id_cache[key]:
                    relief_cache[key] = fetch_team_relief(team_id_cache[key], season)
            except Exception:
                pass
        return relief_cache[key]

    def _today_et():
        try:
            from zoneinfo import ZoneInfo
            return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
        except Exception:
            return datetime.now(timezone.utc).strftime("%Y-%m-%d")
```

**Pitcher branch** — after the `inputs = {...}` assignment, add:

```python
                matchup = {"workload": pitcher_workload(splits, _today_et())}
                p_platoon = _platoon(pid, "pitching")
                if p_platoon:
                    mix = None
                    opp_team = (prop.get("opponent") or team_info.get("opponent") or "")
                    order = _lineup_sides(team_info.get("game_pk")).get(str(opp_team).lower())
                    if order:
                        mix = {"L": 0, "R": 0, "S": 0}
                        for opid in order[:9]:
                            b = (_hand(opid) or {}).get("bat")
                            if b in mix:
                                mix[b] += 1
                    matchup["platoon"] = {
                        "k_pct_vs_lhb": round((p_platoon.get("vl") or {}).get("k_pct", 0.0), 4),
                        "k_pct_vs_rhb": round((p_platoon.get("vr") or {}).get("k_pct", 0.0), 4),
                        "opp_lineup_hand_mix": mix,
                    }
                else:
                    gaps.append("platoon")
```

**Hitter branch** — replace the current `stats = {"per_pa_rate": rate, "park_factor": park}` line and the `inputs = {...}` block with:

```python
                rate_key = "hits_per_pa" if prop_type == "Hits" else "tb_per_pa"
                matchup = {"workload": hitter_workload(splits, _today_et())}
                starter = team_info.get("opp_pitcher") or {}
                pmult, pblock = hitter_platoon(
                    _platoon(pid, "hitting"), (_hand(starter.get("id")) or {}).get("pitch"),
                    rate_key, rate)
                if pblock:
                    pblock["overall"]["pa"] = agg.get("pa")
                    matchup["platoon"] = pblock
                else:
                    gaps.append("platoon")

                slot = _lineup(team_info.get("game_pk")).get(pid)
                expected_pa = expected_pa_for_slot(slot)
                matchup["lineup"] = {"slot": slot, "posted": slot is not None}
                if slot is None:
                    gaps.append("lineup_unposted")

                relief = _relief(prop.get("opponent") or team_info.get("opponent"))
                if relief:
                    matchup["opp_bullpen"] = {k: (round(v, 4) if isinstance(v, float) else v)
                                              for k, v in relief.items()}
                else:
                    gaps.append("bullpen")

                stats = {"per_pa_rate": rate, "park_factor": park,
                         "platoon_mult": pmult, "expected_pa": expected_pa}
                # (keep the existing opp_pitcher_factor lines that follow, unchanged)
```

and extend the hitter `inputs` dict (replacing `"expected_pa": 4.3`):

```python
                inputs = {"model": "hitter_per_pa", "season": season,
                          "per_pa_rate": round(rate, 4), "per_pa_rate_raw": round(rate_raw, 4),
                          "expected_pa": round(expected_pa, 2),
                          "expected_pa_source": "lineup_slot" if slot is not None else "default",
                          "platoon_mult": round(pmult, 3),
                          "park_factor": park, "games_sampled": agg["games"],
                          "opp_pitcher_factor": round(stats.get("opp_pitcher_factor", 1.0), 3)}
```

Note: the existing opposing-starter BAA block sets `stats["opp_pitcher_factor"]` AFTER `stats` is created — keep that ordering (create `stats` first, BAA block mutates it, `inputs` reads it last), matching the current file's flow.

Deliberate simplification vs the spec's error-handling table: an unannounced opposing starter records the `platoon` gap (not a separate `starter_unconfirmed` entry) — one gap name per missing matchup input keeps the data_gaps slices clean. Do not add a second gap name.

Finally, add `"matchup": matchup` to the enricher's returned dict (beside `"opponent_context"`), and in `_to_reasoning_packet` add `"matchup": entry["matchup"],` to `reasoning_view` (after `opponent_context`). Also initialize `matchup = {}` next to `gaps, opponent_context = [], None` so the non-branch path stays safe.

- [ ] **Step 4: Run the full Python suite**

Run: `python -m pytest tests/ -q` — ALL PASS (existing `test_scan.py` packet tests updated per Step 1's `_entry` note).

- [ ] **Step 5: Commit**

```bash
git add edge/scan.py tests/test_scan.py
git commit -m "feat(matchup): enricher builds matchup block; platoon + lineup PA enter the projection"
```

---

### Task 7: Board entry + blind export carry `matchup`; open PR-1

**Files:**
- Modify: `edge/board.py` (`build_board_entry`)
- Modify: `dashboard/lib/types.ts` (`Prop`)
- Modify: `dashboard/lib/exportList.ts`
- Test: `tests/test_board.py`, `dashboard/__tests__/exportList.test.ts` (append)

**Interfaces:**
- Produces: board entries gain `"matchup": dict | None` (None for non-projectable); `Prop` gains `matchup: unknown | null`; blind export items gain `matchup` verbatim (it is line-free by construction — no sanitizing needed).

- [ ] **Step 1: Failing tests**

Append to `tests/test_board.py` (reuse its stub-enrich pattern; the enrich stub returns the enriched dict, so just add `"matchup"` to it):

```python
def test_board_entry_carries_matchup():
    enriched = {"projection": {"mu": 1.0, "prob_over": 0.6, "variance_class": "medium"},
                "inputs": {}, "recent_form": None, "splits": None,
                "opponent_context": None, "conditions": None, "data_gaps": [],
                "matchup": {"lineup": {"slot": 3, "posted": True}}}
    entry = build_board_entry({"player": "A", "prop_type": "Hits", "line": 1.5,
                               "platform": "PrizePicks"}, enriched)
    assert entry["matchup"] == {"lineup": {"slot": 3, "posted": True}}


def test_skipped_entry_matchup_none():
    entry = build_board_entry({"player": "A", "prop_type": "Hits", "line": 1.5,
                               "platform": "PrizePicks"}, {"skip_reason": "not_projectable"})
    assert entry["matchup"] is None
```

Append to `dashboard/__tests__/exportList.test.ts` (extend the existing `exportProp()` fixture with a `matchup` value first: add `matchup: { lineup: { slot: 2, posted: true } },` to the object it returns):

```ts
  it("blind export carries the matchup block (line-free by construction)", () => {
    const [item] = buildExport([exportProp()]);
    expect(item.matchup).toEqual({ lineup: { slot: 2, posted: true } });
  });
```

- [ ] **Step 2: Run to verify failures**

Run: `python -m pytest tests/test_board.py -q` — FAIL (KeyError `matchup`).
Run: `cd dashboard` then `npx vitest run __tests__/exportList.test.ts` — FAIL (matchup undefined).

- [ ] **Step 3: Implement**

`edge/board.py` — in `build_board_entry`, add to the non-projectable `base.update({...})`: `"matchup": None,` (beside `"opponent_context": None`); and to the projectable `base.update({...})`: `"matchup": enriched.get("matchup"),` (beside `"opponent_context"`).

`dashboard/lib/types.ts` — in `Prop`, after `conditions: unknown | null;`:

```ts
  matchup: unknown | null;      // platoon/lineup/workload/bullpen context (line-free)
```

`dashboard/lib/exportList.ts` — in the item object, after `splits: p.splits,`:

```ts
        matchup: p.matchup,
```

- [ ] **Step 4: Full check both stacks**

Run: `python -m pytest tests/ -q` — ALL PASS.
Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — ALL PASS (if any test fixture builds a `Prop` literal without `matchup` — e.g. slipBuilder.test.ts's `prop()` helper or the exportList fixture — add `matchup: null,`).

- [ ] **Step 5: Commit + open PR-1**

```bash
git add edge/board.py dashboard/lib/types.ts dashboard/lib/exportList.ts tests/test_board.py dashboard/__tests__/exportList.test.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(matchup): board + blind export carry the matchup block"
git push -u origin feat/matchup-ingestors
gh pr create --title "feat: matchup ingestors — platoon, lineup, workload, bullpen" --body "Per docs/superpowers/specs/2026-07-03-the-edge-matchup-ingestors-design.md: four fail-soft StatsAPI ingestors feed a line-free matchup block into the blind packet; platoon rate + lineup-slot expected PA enter the projection (hooks already existed); rest/bullpen stay packet-only."
```

After review: `gh pr merge --merge`. Then prove it live: `gh workflow run scan.yml`, wait ~2 min, `gh run list --workflow=scan.yml --limit 1` → success, and check the log (`gh run view --log | grep -i "board:"`) shows a normal board line (no crash, similar focus count).

---

### Task 8: Eval v3 filter (PR-2)

**Files:**
- Modify: `dashboard/lib/eval.ts`
- Test: `dashboard/__tests__/eval.test.ts` (append)

**Interfaces:**
- Produces: `export const isV3Pick = (p: SkillPick) => boolean`; `summarizeEval` filters its input through it first — every section (totals, slices, banner) counts v3+ picks only.

- [ ] **Step 1: Failing test** (append to `dashboard/__tests__/eval.test.ts`, reusing its pick-fixture helper — if it has none, build picks as object literals matching `SkillPick` with `model_version` set)

```ts
  it("excludes pre-v3 picks from every section", () => {
    const v2 = { ...basePick(), model_version: "v2.1", result: "Win" };   // basePick() = the file's existing fixture helper
    const v3 = { ...basePick(), model_version: "v3.2", result: "Loss" };
    const s = summarizeEval([v2, v2, v2, v3]);
    expect(s.totalPicks).toBe(1);          // v2 rows invisible
    expect(s.decided).toBe(1);
    expect(s.hitRate).toBe(0);             // the v2 Wins must not inflate it
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/eval.test.ts` — FAIL (totalPicks 4).

- [ ] **Step 3: Implement in `dashboard/lib/eval.ts`**

Branch first:

```bash
git checkout main
git pull
git checkout -b feat/eval-v3-skill-v3-2
```

Add above `summarizeEval`:

```ts
/** The April v2.x rows predate the v3 workflow (different sports, no provenance
 * contract) — they'd pollute calibration and completeness forever. History stays in
 * Airtable; the Eval math sees v3+ only. */
export const isV3Pick = (p: SkillPick) =>
  p.model_version != null && p.model_version.startsWith("v3");
```

and make the function's first line filter:

```ts
export function summarizeEval(allPicks: SkillPick[]): EvalSummary {
  const picks = allPicks.filter(isV3Pick);
```

(the rest of the body already reads from `picks` — rename the parameter only).

- [ ] **Step 4: Run + commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — ALL PASS.

```bash
git add dashboard/lib/eval.ts dashboard/__tests__/eval.test.ts
git commit -m "fix(eval): count v3+ picks only — pre-v3 April rows no longer pollute the metrics"
```

---

### Task 9: Skill v3.2 + bundle; open PR-2

**Files:**
- Modify: `the-edge-SKILL-v3.0.md`
- Regenerate: `the-edge.skill`

- [ ] **Step 1: Edit `the-edge-SKILL-v3.0.md`** (find by content; read the file first)

1. **Version fields (PR #19's lesson — every identifying spot):** grep the file for `3.1` and bump each identifying occurrence to `3.2`: the frontmatter `last_updated` (set to `July 2026 (v3.2 — matchup ingestors)`), the header/footer banner lines, and the logging contract's `Model Version` value (`v3.1` → `v3.2`).
2. **Sample packet:** in the JSON example packet, add after the `conditions` entry:

```json
    "matchup": {
      "platoon": { "opp_starter_hand": "L", "vs_hand": { "pa": 120, "rate": 0.30 }, "overall": { "pa": 420, "rate": 0.25 }, "factor_applied": 1.13 },
      "lineup": { "slot": 2, "posted": true },
      "workload": { "games_last_7": 6 },
      "opp_bullpen": { "k_pct": 0.26, "era": 3.98, "ip": 450.3 }
    },
```

3. **Field-notes list** (where `projection.mu` etc. are described), add:

```markdown
- `matchup` — pre-assembled matchup facts: platoon split vs tonight's starter hand (with the factor the model already applied — do NOT double-count it), posted lineup slot, recent workload, and the opposing bullpen's quality. **Analyze these; do not re-research them.** `lineup.posted=false` means lineups weren't out at scan time — treat slot as unknown. Pitcher packets carry `platoon.k_pct_vs_lhb/rhb` and, when lineups are posted, the opposing lineup's handedness mix.
```

4. **Reasoning steps:** in the step that covers matchup/opponent analysis, add one instruction line:

```markdown
Use the packet's `matchup` block as the primary source for platoon, lineup, workload, and bullpen reads — it is pre-fetched and consistent. The `umpire` and `injury-news` Key Factors remain self-sourced: tag them only when you actually know the fact, and record a DATA GAP when you looked and couldn't confirm.
```

5. **Changelog:** append:

```markdown
v3.2 — matchup ingestors: the focus packet now carries a `matchup` block (platoon vs starter hand, posted lineup slot, rest/workload, opposing bullpen). Platoon and lineup-slot expected PA are already applied inside the model's projection (`inputs.platoon_mult`, `inputs.expected_pa`) — reason over them without double-counting. Umpire and injury-news stay self-sourced with explicit DATA GAPs. Model Version = v3.2.
```

- [ ] **Step 2: Rebuild the bundle (Python zipfile — PR #18's lesson)**

```bash
python -c "import zipfile; z=zipfile.ZipFile('the-edge.skill','w',zipfile.ZIP_DEFLATED); z.write('the-edge-SKILL-v3.0.md','the-edge/SKILL.md'); z.close(); print(zipfile.ZipFile('the-edge.skill').namelist())"
```

Expected output: `['the-edge/SKILL.md']`.

- [ ] **Step 3: Commit + open PR-2**

```bash
git add the-edge-SKILL-v3.0.md the-edge.skill
git commit -m "feat(skill): v3.2 — matchup block is analysis input; umpire/injury stay self-sourced"
git push -u origin feat/eval-v3-skill-v3-2
gh pr create --title "feat: Eval v3 filter + skill v3.2" --body "Eval math counts v3+ picks only (April v2.x rows stay as history). Skill v3.2 consumes the matchup block from PR feat/matchup-ingestors; Model Version bumps (resets the review cohort, correctly, since inputs changed)."
```

After review: `gh pr merge --merge`.

- [ ] **Step 4: MANUAL (user): upload `the-edge.skill` via Claude Desktop's skill UI**, run `/the-edge`, confirm the banner says **v3.2**.

---

### Task 10: Final verification + deploy (manual gate)

- [ ] **Step 1: Green sweep on `main`**

```bash
git checkout main
git pull
python -m pytest tests/ -q
```

Then `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

- [ ] **Step 2: Prove the ingestors on a real evening scan**

`gh workflow run scan.yml` during the ET evening window (lineups posted), then `gh run view --log` on the completed run: no ingestor crash, and download the published board (`curl -s <BOARD_BLOB_URL from Vercel> | python -m json.tool | grep -A6 "\"matchup\""` or open the dashboard) — focus props show `matchup` with `lineup.posted: true` and platoon blocks; `inputs.expected_pa_source` reads `lineup_slot` for hitters in posted lineups.

- [ ] **Step 3: MANUAL — deploy the dashboard (needs explicit per-session OK)**

```bash
cd dashboard
npx vercel --prod --yes
```

- [ ] **Step 4: Post-deploy smoke**

- Eval tab: totals reflect v3+ picks only (the 38 April rows disappear from the counts).
- Export focus (lines OFF): pasted JSON items contain `matchup` and still contain **no** `line`, `prob_over`, `lean`, `over`, `over_count`, or `over_rate_vs_current_line` keys.
- Remind the user: upload the v3.2 bundle (Task 9 Step 4) before the next real night, so the picks log `Model Version = v3.2` against the new inputs.

---

## Out of scope (per spec)

Umpire + injury-news ingestors (scraping-dependent). Modeling rest/bullpen numerically. NBA/NHL ingestors. Dashboard redesign (sub-project 3). Weather-in-projector.
