# Build ① — Odds Scouting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every projectable prop carry `edge = my_P − breakeven`, priced off the realized DFS slip payout, and surface it on the board and dashboard.

**Architecture:** Recover the per-side odds Underdog already ships (and apply a flat PrizePicks assumption), convert them to a breakeven via the most-efficient-slip model, compute edge for the model's leaned side, attach it per-platform to each board entry, rank the focus set by best edge, and display it. Pure-function odds math in a new `edge/odds.py`; everything else is additive wiring.

**Tech Stack:** Python 3 (pytest) for the engine; Next.js + TypeScript (Vitest) for the dashboard.

**Spec:** `docs/superpowers/specs/2026-06-23-the-edge-betting-layer-design.md`

**Conventions:** TDD (failing test → minimal code → green → commit). DRY/YAGNI. End every commit message with the repo trailer: `Co-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>`. Run Python tests from the repo root; run dashboard tests from `dashboard/`.

**Key facts locked during design (verified against `ud_v6_sample.json`):**
- Underdog `over_under_lines[].options[]` carries per-side `american_price` + `payout_multiplier` (choice `higher`=over, `lower`=under). 100% of options priced. ~29% of lines are single-sided.
- DFS breakeven = `1 / (efficient_slip_per_leg_decimal × payout_multiplier)`. Efficient base: Underdog **1.8708** (2-pick 3.5x), PrizePicks **1.8206** (5-pick 20x).
- PrizePicks standard props expose no per-pick odds → treated as `payout_multiplier = 1.0` → flat **0.5493 (-122)**.
- `my_P` = projection `prob_over` for an OVER lean, `1 − prob_over` for UNDER. `edge = my_P − breakeven` for the leaned side. Best edge across a prop's platforms is the routing signal.

---

## File Structure

| File | Responsibility | Action |
|------|----------------|--------|
| `edge/odds.py` | Pure odds math: slip tables, efficient base, breakeven, American→implied, edge | Create |
| `tests/test_odds.py` | Unit tests for `edge/odds.py` | Create |
| `edge/sources.py` | `normalize_prop` gains `odds`; `dedupe_props` carries `odds_by_platform` | Modify |
| `tests/test_sources.py` | Tests for the odds-carrying behavior | Modify |
| `edge/data/underdog.py` | Extract per-side odds from `options[]` | Modify |
| `tests/data/test_underdog.py` | Test odds extraction | Modify |
| `edge/board.py` | `edge_block()` + attach `edge` to entries + rank by best edge | Modify |
| `tests/test_board.py` | Tests for edge block, attach, and edge-ranking | Modify |
| `edge/scan.py` | Reasoning packet `meta` carries `edge` | Modify |
| `tests/test_scan.py` | Unit test for the packet (no network) | Create |
| `dashboard/lib/types.ts` | `Edge` / `PlatformEdge` types; optional `Prop.edge` | Modify |
| `dashboard/lib/format.ts` | `fmtEdgePts()` | Modify |
| `dashboard/__tests__/format.test.ts` | Test `fmtEdgePts` | Modify |
| `dashboard/components/PropRow.tsx` | Render the edge chip | Modify |
| `dashboard/fixtures/sample_board.json` | Demo `edge` on the top prop so fixture mode shows it | Modify |

---

## Part A — The odds engine (Python)

### Task 1: `edge/odds.py` — pure odds math

**Files:**
- Create: `edge/odds.py`
- Test: `tests/test_odds.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_odds.py
import pytest
from edge.odds import (
    UNDERDOG_STANDARD, PRIZEPICKS_POWER, efficient_base_decimal,
    UD_BASE, PP_BASE, dfs_breakeven, american_to_implied, compute_edge,
)


def test_efficient_base_picks_the_most_efficient_slip():
    # Underdog 2-pick (3.5x) -> 1.8708 ; PrizePicks 5-pick (20x) -> 1.8206
    assert efficient_base_decimal(UNDERDOG_STANDARD) == pytest.approx(1.8708, abs=1e-4)
    assert efficient_base_decimal(PRIZEPICKS_POWER) == pytest.approx(1.8206, abs=1e-4)
    assert UD_BASE == pytest.approx(1.8708, abs=1e-4)
    assert PP_BASE == pytest.approx(1.8206, abs=1e-4)


def test_dfs_breakeven_scales_with_payout_multiplier():
    assert dfs_breakeven(UD_BASE, 1.0) == pytest.approx(0.5345, abs=1e-4)   # -115
    assert dfs_breakeven(PP_BASE, 1.0) == pytest.approx(0.5493, abs=1e-4)   # -122
    assert dfs_breakeven(UD_BASE, 0.73) == pytest.approx(0.7322, abs=1e-4)  # easy pick
    assert dfs_breakeven(UD_BASE, 1.5) == pytest.approx(0.3564, abs=1e-4)   # hard pick


def test_american_to_implied_known_values():
    assert american_to_implied(-157) == pytest.approx(0.6109, abs=1e-4)
    assert american_to_implied(115) == pytest.approx(0.4651, abs=1e-4)
    assert american_to_implied(-122) == pytest.approx(0.5495, abs=1e-4)


def test_compute_edge_is_my_p_minus_breakeven():
    assert compute_edge(0.62, 0.5345) == pytest.approx(0.0855, abs=1e-4)
    assert compute_edge(0.50, 0.5493) == pytest.approx(-0.0493, abs=1e-4)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_odds.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.odds'`

- [ ] **Step 3: Write the implementation**

```python
# edge/odds.py
"""Odds -> breakeven -> edge. Reasoning still picks the side; this only prices it.

DFS pays via the slip, not the tagged per-pick odds, so breakeven comes from the
most efficient standard slip's per-leg decimal scaled by the pick's payout
multiplier:  breakeven = 1 / (efficient_base_decimal * payout_multiplier).
American odds are only for single-bet books (reference / future build ③).
"""

# Most efficient *standard* slip per platform: {n_picks: total_multiplier}.
UNDERDOG_STANDARD = {2: 3.5, 3: 6.5, 4: 10, 5: 20, 6: 35, 7: 65, 8: 120}
PRIZEPICKS_POWER = {2: 3, 3: 6, 4: 10, 5: 20, 6: 25}


def efficient_base_decimal(slip_table):
    """Per-leg decimal of the most efficient slip (the size whose per-leg payout is
    highest = whose per-leg breakeven is lowest), assuming 1.0x legs."""
    return max(mult ** (1.0 / n) for n, mult in slip_table.items())


UD_BASE = efficient_base_decimal(UNDERDOG_STANDARD)   # 1.8708 (2-pick 3.5x)
PP_BASE = efficient_base_decimal(PRIZEPICKS_POWER)    # 1.8206 (5-pick 20x)


def dfs_breakeven(base_decimal, payout_multiplier):
    """Breakeven probability for a DFS leg priced off the efficient slip."""
    return 1.0 / (base_decimal * payout_multiplier)


def american_to_implied(american):
    """Breakeven implied by American odds (single-bet books / reference only)."""
    a = float(american)
    return (-a) / ((-a) + 100.0) if a < 0 else 100.0 / (a + 100.0)


def compute_edge(my_p, breakeven):
    """How far our probability clears the price, in probability points."""
    return my_p - breakeven
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/test_odds.py -q`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add edge/odds.py tests/test_odds.py
git commit
```
Message: `feat(odds): efficient-slip breakeven + edge math`

---

### Task 2: Underdog parser — extract per-side odds

**Files:**
- Modify: `edge/sources.py` (`normalize_prop` gains `odds`)
- Modify: `edge/data/underdog.py` (`parse_over_unders` extracts odds)
- Test: `tests/data/test_underdog.py`

- [ ] **Step 1: Add `odds` to `normalize_prop`** (`edge/sources.py`)

Replace the existing `normalize_prop` with:

```python
def normalize_prop(player, prop_type, line, platform, team=None, opponent=None, odds=None):
    """One canonical prop shape used everywhere downstream. `odds` (Underdog only)
    is {'over': {'american': int|None, 'multiplier': float|None}, 'under': {...}}
    or None for books that don't price per pick (e.g. PrizePicks standard)."""
    return {
        "player": player,
        "prop_type": prop_type,
        "line": float(line),
        "platform": platform,
        "team": team,
        "opponent": opponent,
        "odds": odds,
    }
```

- [ ] **Step 2: Write the failing test** (append to `tests/data/test_underdog.py`)

```python
PAYLOAD_WITH_ODDS = {
    "players": [{"id": "pl1", "first_name": "Framber", "last_name": "Valdez",
                 "sport_id": "MLB", "team_id": "tHOU"}],
    "appearances": [{"id": "a1", "player_id": "pl1", "team_id": "tHOU", "match_id": "g1"}],
    "games": [{"id": "g1", "matchup_text": "HOU @ SEA",
               "home_team_id": "tSEA", "away_team_id": "tHOU"}],
    "over_under_lines": [
        {"stat_value": 4.5,
         "over_under": {"category": "player_prop",
                        "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}},
         "options": [
             {"choice": "higher", "american_price": "-157", "payout_multiplier": "0.82"},
             {"choice": "lower", "american_price": "115", "payout_multiplier": "1.03"},
         ]},
    ],
}


def test_extracts_per_side_odds():
    p = parse_over_unders(PAYLOAD_WITH_ODDS)[0]
    assert p["player"] == "Framber Valdez"
    assert p["odds"]["over"] == {"american": -157, "multiplier": 0.82}
    assert p["odds"]["under"] == {"american": 115, "multiplier": 1.03}


def test_odds_is_none_when_no_options():
    # The original PAYLOAD has no options -> odds is None, nothing breaks.
    p = parse_over_unders(PAYLOAD)[0]
    assert p["odds"] is None
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python -m pytest tests/data/test_underdog.py -q`
Expected: FAIL — `KeyError: 'odds'` / `TypeError` (parser doesn't pass odds yet)

- [ ] **Step 4: Implement odds extraction** (`edge/data/underdog.py`)

Add this helper above `parse_over_unders`:

```python
_CHOICE_SIDE = {"higher": "over", "lower": "under"}


def _parse_odds(options):
    """Per-side odds from an Underdog line's options. None if nothing priced."""
    sides = {}
    for o in options or []:
        side = _CHOICE_SIDE.get(o.get("choice"))
        if not side:
            continue
        ap, pm = o.get("american_price"), o.get("payout_multiplier")
        sides[side] = {
            "american": int(ap) if ap not in (None, "") else None,
            "multiplier": float(pm) if pm not in (None, "") else None,
        }
    return sides or None
```

Then in `parse_over_unders`, change the `props.append(normalize_prop(...))` call to pass odds:

```python
        props.append(normalize_prop(
            player=name,
            prop_type=canonical_stat(astat.get("display_stat")),
            line=line_val,
            platform="Underdog",
            team=team,
            opponent=opponent,
            odds=_parse_odds(line.get("options")),
        ))
```

- [ ] **Step 5: Run it to verify it passes**

Run: `python -m pytest tests/data/test_underdog.py tests/test_sources.py -q`
Expected: PASS (existing Underdog/sources tests still green; 2 new pass)

- [ ] **Step 6: Commit**

```bash
git add edge/sources.py edge/data/underdog.py tests/data/test_underdog.py
git commit
```
Message: `feat(underdog): recover per-side american_price + payout_multiplier`

---

### Task 3: `dedupe_props` carries per-platform odds

**Files:**
- Modify: `edge/sources.py` (`dedupe_props`)
- Test: `tests/test_sources.py`

- [ ] **Step 1: Write the failing test** (append to `tests/test_sources.py`)

```python
def test_dedupe_keeps_each_books_odds():
    ud_odds = {"over": {"american": -112, "multiplier": 1.0},
               "under": {"american": -108, "multiplier": 1.0}}
    props = [
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "PrizePicks"),          # no odds
        normalize_prop("Hunter Brown", "Strikeouts", 6.5, "Underdog", odds=ud_odds),
    ]
    out = dedupe_props(props)
    assert len(out) == 1
    e = out[0]
    assert set(e["platforms"]) == {"PrizePicks", "Underdog"}
    # Underdog's odds survive even though PrizePicks was seen first
    assert e["odds_by_platform"]["PrizePicks"] is None
    assert e["odds_by_platform"]["Underdog"] == ud_odds
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_sources.py::test_dedupe_keeps_each_books_odds -q`
Expected: FAIL — `KeyError: 'odds_by_platform'`

- [ ] **Step 3: Implement** — replace `dedupe_props` in `edge/sources.py`

```python
def dedupe_props(props):
    """Collapse the same (player, prop_type, line) offered on multiple books into a
    single entry — for reasoning it's one bet. Every book is recorded in 'platforms';
    each book's odds are kept in 'odds_by_platform' so the price survives the collapse
    (a PrizePicks-first prop no longer drops Underdog's odds)."""
    out = {}
    for p in props:
        key = (str(p["player"]).lower(), str(p["prop_type"]).lower(), float(p["line"]))
        if key in out:
            entry = out[key]
            if p["platform"] not in entry["platforms"]:
                entry["platforms"].append(p["platform"])
            entry["odds_by_platform"][p["platform"]] = p.get("odds")
        else:
            entry = dict(p)
            entry["platforms"] = [p["platform"]]
            entry["odds_by_platform"] = {p["platform"]: p.get("odds")}
            out[key] = entry
    return list(out.values())
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/test_sources.py -q`
Expected: PASS (all sources tests, including the existing `test_dedupe_collapses_same_line_across_books`)

- [ ] **Step 5: Commit**

```bash
git add edge/sources.py tests/test_sources.py
git commit
```
Message: `feat(sources): dedupe carries per-platform odds`

---

### Task 4: `edge_block()` — breakeven + edge for the leaned side

**Files:**
- Modify: `edge/board.py`
- Test: `tests/test_board.py`

- [ ] **Step 1: Write the failing test** (append to `tests/test_board.py`)

```python
import pytest
from edge.board import edge_block


def test_edge_block_underdog_over_uses_higher_side():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"over": {"american": -157, "multiplier": 0.82},
                     "under": {"american": 115, "multiplier": 1.03}}}
    eb = edge_block(prop, 0.62)            # prob_over .62 -> OVER, my_p = .62
    assert eb["side"] == "over"
    assert eb["my_p"] == 0.62
    assert eb["best"]["platform"] == "Underdog"
    assert eb["best"]["breakeven"] == pytest.approx(0.6519, abs=1e-3)   # 1/(1.8708*0.82)
    assert eb["best"]["edge"] == pytest.approx(-0.0319, abs=1e-3)


def test_edge_block_prizepicks_is_flat():
    prop = {"player": "x", "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks", "odds": None}
    eb = edge_block(prop, 0.62)
    assert eb["best"]["platform"] == "PrizePicks"
    assert eb["best"]["breakeven"] == pytest.approx(0.5493, abs=1e-3)
    assert eb["best"]["edge"] == pytest.approx(0.0707, abs=1e-3)


def test_edge_block_picks_best_platform_across_books():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5,
            "platforms": ["PrizePicks", "Underdog"],
            "odds_by_platform": {"PrizePicks": None,
                                 "Underdog": {"over": {"american": -112, "multiplier": 1.0}}}}
    eb = edge_block(prop, 0.62)            # UD over 1.0x -> .5345 (edge .0855) beats PP .5493
    assert eb["best"]["platform"] == "Underdog"
    assert eb["best"]["edge"] == pytest.approx(0.0855, abs=1e-3)
    assert set(eb["by_platform"]) == {"PrizePicks", "Underdog"}


def test_edge_block_under_uses_under_side_and_complement():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"over": {"american": -300, "multiplier": 0.6},
                     "under": {"american": 200, "multiplier": 1.5}}}
    eb = edge_block(prop, 0.30)            # prob_over .30 -> UNDER, my_p = .70
    assert eb["side"] == "under"
    assert eb["my_p"] == 0.70
    assert eb["best"]["breakeven"] == pytest.approx(0.3564, abs=1e-3)   # 1/(1.8708*1.5)
    assert eb["best"]["edge"] == pytest.approx(0.3436, abs=1e-3)


def test_edge_block_none_when_leaned_side_unpriced():
    prop = {"player": "x", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
            "odds": {"under": {"american": 115, "multiplier": 1.03}}}   # only under priced
    eb = edge_block(prop, 0.62)            # leans OVER but no over odds
    assert eb["best"] is None
    assert eb["by_platform"] == {}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_board.py -q`
Expected: FAIL — `ImportError: cannot import name 'edge_block'`

- [ ] **Step 3: Implement** — add to `edge/board.py` (after the `_lean` function, and add the import at the top)

At the top, alongside the existing `from edge.prerank import prerank_score`:

```python
from edge.odds import UD_BASE, PP_BASE, dfs_breakeven, compute_edge
```

Then add:

```python
def _platform_kind(platform):
    name = str(platform or "").lower()
    if "underdog" in name or name == "ud":
        return "ud"
    if "prizepicks" in name or name == "pp":
        return "pp"
    return None


def _side_and_p(prob_over, lean):
    """The side we'd bet and our probability for it (OVER/neutral -> over side)."""
    if lean == "UNDER":
        return "under", 1.0 - prob_over
    return "over", prob_over


def edge_block(prop, prob_over):
    """Per-platform breakeven + edge for the model's leaned side, plus the best.
    PrizePicks is flat (1.0x); Underdog uses the leaned side's payout_multiplier.
    Returns {my_p, side, best: {platform, breakeven, edge}|None, by_platform}."""
    side, my_p = _side_and_p(prob_over, _lean(prob_over))
    platforms = prop.get("platforms") or ([prop["platform"]] if prop.get("platform") else [])
    obp = prop.get("odds_by_platform")
    if obp is None:
        obp = {prop["platform"]: prop.get("odds")} if prop.get("platform") else {}

    by_platform = {}
    for platform in platforms:
        kind = _platform_kind(platform)
        if kind == "pp":
            be = dfs_breakeven(PP_BASE, 1.0)
        elif kind == "ud":
            mult = ((obp.get(platform) or {}).get(side) or {}).get("multiplier")
            if mult is None:
                continue
            be = dfs_breakeven(UD_BASE, mult)
        else:
            continue
        by_platform[platform] = {"breakeven": round(be, 4),
                                 "edge": round(compute_edge(my_p, be), 4)}

    best = None
    if by_platform:
        bp = max(by_platform, key=lambda k: by_platform[k]["edge"])
        best = {"platform": bp, **by_platform[bp]}
    return {"my_p": round(my_p, 4), "side": side, "best": best, "by_platform": by_platform}
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/test_board.py -q`
Expected: PASS (5 new edge_block tests + existing board tests still green)

- [ ] **Step 5: Commit**

```bash
git add edge/board.py tests/test_board.py
git commit
```
Message: `feat(board): edge_block prices the leaned side per platform`

---

### Task 5: Attach `edge` to entries and rank the focus set by edge

**Files:**
- Modify: `edge/board.py` (`build_board_entry`, `build_board`)
- Test: `tests/test_board.py`

- [ ] **Step 1: Write the failing test** (append to `tests/test_board.py`)

```python
def test_entry_carries_edge_block():
    edge = {"my_p": 0.82, "side": "over",
            "best": {"platform": "Underdog", "breakeven": 0.55, "edge": 0.27},
            "by_platform": {"Underdog": {"breakeven": 0.55, "edge": 0.27}}}
    e = build_board_entry(PROP, ENRICHED, rank=1, in_focus=True, prerank=0.1, edge=edge)
    assert e["edge"]["best"]["edge"] == 0.27


def test_unprojectable_entry_has_null_edge():
    e = build_board_entry(PROP, {"skip_reason": "player_id_unresolved"})
    assert e["edge"] is None


def test_build_board_ranks_by_best_edge():
    props = [
        {"player": "Lo", "prop_type": "Hits", "line": 1.5,
         "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}},
        {"player": "Hi", "prop_type": "Hits", "line": 1.5,
         "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}},
    ]
    E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
    em = {"Lo": {**E, "projection": {"mu": 1, "prob_over": 0.58, "variance_class": "stable"}},
          "Hi": {**E, "projection": {"mu": 1, "prob_over": 0.70, "variance_class": "stable"}}}
    entries = build_board(props, lambda p: em[p["player"]], top_n=1)
    bp = {e["player"]: e for e in entries}
    # both PP-flat (0.5493); Hi has the bigger edge -> rank 1, in focus
    assert bp["Hi"]["rank"] == 1 and bp["Hi"]["in_focus"] is True
    assert bp["Lo"]["rank"] == 2 and bp["Lo"]["in_focus"] is False
    assert bp["Hi"]["edge"]["best"]["edge"] == pytest.approx(0.1507, abs=1e-3)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_board.py -q`
Expected: FAIL — `build_board_entry() got an unexpected keyword argument 'edge'`

- [ ] **Step 3: Implement** — in `edge/board.py`

(a) Add `edge=None` to `build_board_entry` and attach it. Change the signature and both `base.update(...)` blocks:

```python
def build_board_entry(prop, enriched, rank=None, in_focus=False, prerank=None, edge=None):
```

In the **not-projectable** branch (`if "projection" not in enriched:`), add `"edge": None,` to the `base.update({...})` dict. In the **projectable** branch, add `"edge": edge,` to its `base.update({...})` dict.

(b) Replace `build_board` so it computes the edge block, ranks by best edge (prerank as tiebreaker), and passes edge through:

```python
def build_board(props, enrich, top_n=15):
    """Build all board entries. Every prop is kept. Projectable props are ranked by
    best available edge (prerank score breaks ties); the top `top_n` get in_focus.
    Props whose leaned side has no price sort below priced ones, above unprojectable."""
    scored, skipped = [], []
    for prop in props:
        e = enrich(prop)
        if "projection" not in e:
            skipped.append(build_board_entry(prop, e))
            continue
        prob_over = e["projection"]["prob_over"]
        eb = edge_block(prop, prob_over)
        prerank = prerank_score(prob_over, e["projection"]["variance_class"])
        best_edge = eb["best"]["edge"] if eb["best"] else -999.0
        scored.append((best_edge, prerank, prop, e, eb))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    ranked = [build_board_entry(prop, e, rank=i, in_focus=(i <= top_n),
                                prerank=round(pr, 4), edge=eb)
              for i, (be, pr, prop, e, eb) in enumerate(scored, start=1)]
    return ranked + skipped
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/test_board.py -q`
Expected: PASS — including the existing `test_build_board_ranks_focus_and_keeps_unprojectable` (A is PP-priced so it ranks 1; B has no Underdog odds so it sorts to 2; Z stays unprojectable last).

- [ ] **Step 5: Run the full Python suite to confirm no regressions**

Run: `python -m pytest -q`
Expected: PASS (all prior tests + the new ones)

- [ ] **Step 6: Commit**

```bash
git add edge/board.py tests/test_board.py
git commit
```
Message: `feat(board): attach edge to entries and rank focus by edge`

---

### Task 6: Reasoning packet carries edge

**Files:**
- Modify: `edge/scan.py` (`_to_reasoning_packet`)
- Create: `tests/test_scan.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_scan.py
from edge.scan import _to_reasoning_packet


def test_reasoning_packet_meta_carries_edge():
    entry = {
        "player": "x", "team": None, "opponent": None, "prop_type": "Hits",
        "projection": {"prob_over": 0.6}, "recent_form": None, "splits": None,
        "opponent_context": None, "conditions": None, "inputs": None, "data_gaps": [],
        "line": 1.5, "book": "Underdog", "player_id": 1,
        "edge": {"side": "over", "my_p": 0.6,
                 "best": {"platform": "Underdog", "breakeven": 0.53, "edge": 0.07}},
    }
    pkt = _to_reasoning_packet(entry)
    # edge lives in meta (non-blind), not in the blind reasoning_view
    assert pkt["meta"]["edge"]["best"]["edge"] == 0.07
    assert "edge" not in pkt["reasoning_view"]
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python -m pytest tests/test_scan.py -q`
Expected: FAIL — `KeyError: 'edge'` in `pkt["meta"]`

- [ ] **Step 3: Implement** — in `edge/scan.py`, add `edge` to the `meta` dict in `_to_reasoning_packet`:

```python
        "meta": {"line": entry["line"], "platform": entry["book"],
                 "player_id": entry["player_id"], "edge": entry.get("edge")},
```

- [ ] **Step 4: Run it to verify it passes**

Run: `python -m pytest tests/test_scan.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add edge/scan.py tests/test_scan.py
git commit
```
Message: `feat(scan): reasoning packet meta carries edge`

---

## Part B — Display (dashboard)

> Run all dashboard commands from the `dashboard/` directory.

### Task 7: Edge types

**Files:**
- Modify: `dashboard/lib/types.ts`

- [ ] **Step 1: Add the types** — in `dashboard/lib/types.ts`, add above `export interface Prop {`:

```ts
export interface PlatformEdge {
  breakeven: number;
  edge: number;
}

export interface Edge {
  my_p: number;
  side: "over" | "under";
  best: ({ platform: string } & PlatformEdge) | null;
  by_platform: Record<string, PlatformEdge>;
}
```

- [ ] **Step 2: Add the optional field to `Prop`** — inside `export interface Prop { ... }`, add after `skip_reason: string | null;`:

```ts
  edge?: Edge | null;
```

- [ ] **Step 3: Verify it typechecks**

Run: `npm run build` (or `npx tsc --noEmit`)
Expected: no type errors.

- [ ] **Step 4: Commit**

```bash
git add dashboard/lib/types.ts
git commit
```
Message: `feat(dashboard): Edge types`

---

### Task 8: `fmtEdgePts` formatter

**Files:**
- Modify: `dashboard/lib/format.ts`
- Test: `dashboard/__tests__/format.test.ts`

- [ ] **Step 1: Write the failing test** — add inside the `describe("format", ...)` block in `dashboard/__tests__/format.test.ts`, and add `fmtEdgePts` to the import line at the top:

```ts
  it("fmtEdgePts renders signed edge in points, dash for null", () => {
    expect(fmtEdgePts(0.0855)).toBe("+8.6");
    expect(fmtEdgePts(-0.031)).toBe("-3.1");
    expect(fmtEdgePts(0)).toBe("+0.0");
    expect(fmtEdgePts(null)).toBe("—");
  });
```

- [ ] **Step 2: Run it to verify it fails**

Run: `npx vitest run __tests__/format.test.ts`
Expected: FAIL — `fmtEdgePts is not a function`

- [ ] **Step 3: Implement** — append to `dashboard/lib/format.ts`:

```ts
/** Betting edge in points: 0.0855 -> "+8.6", -0.031 -> "-3.1", null -> "—". */
export function fmtEdgePts(edge: number | null | undefined): string {
  if (edge == null) return "—";
  const pts = edge * 100;
  return `${pts >= 0 ? "+" : ""}${pts.toFixed(1)}`;
}
```

- [ ] **Step 4: Run it to verify it passes**

Run: `npx vitest run __tests__/format.test.ts`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/format.ts dashboard/__tests__/format.test.ts
git commit
```
Message: `feat(dashboard): fmtEdgePts formatter`

---

### Task 9: Render the edge chip + fixture demo

**Files:**
- Modify: `dashboard/components/PropRow.tsx`
- Modify: `dashboard/fixtures/sample_board.json`

- [ ] **Step 1: Render the edge** — in `dashboard/components/PropRow.tsx`:

(a) Extend the import:

```tsx
import { leanColor, signedEdge, fmtSigned, skipReasonLabel, fmtEdgePts, fmtPct } from "@/lib/format";
```

(b) Inside the `{p ? ( <> ... </> ) : ( ... )}` projectable branch, add an edge chip after the existing signed-edge `<span>`:

```tsx
          <span
            className={`hidden w-14 text-right font-mono text-xs sm:block ${
              prop.edge?.best ? (prop.edge.best.edge >= 0 ? "text-over" : "text-under") : "text-faint"
            }`}
            title={
              prop.edge?.best
                ? `edge ${fmtEdgePts(prop.edge.best.edge)} pts · breakeven ${fmtPct(prop.edge.best.breakeven)} · ${prop.edge.best.platform}`
                : "no priced side"
            }
          >
            {prop.edge?.best ? fmtEdgePts(prop.edge.best.edge) : "—"}
          </span>
```

- [ ] **Step 2: Add an `edge` block to the top fixture prop** — in `dashboard/fixtures/sample_board.json`, find the first object in the `"props"` array (the rank-1 entry) and add this key to it (alongside its existing `"skip_reason"` key):

```json
      "edge": {
        "my_p": 0.82,
        "side": "over",
        "best": { "platform": "Underdog", "breakeven": 0.535, "edge": 0.285 },
        "by_platform": { "Underdog": { "breakeven": 0.535, "edge": 0.285 } }
      },
```

- [ ] **Step 3: Verify build + visual check**

Run: `npm run build`
Expected: builds clean. Then `npm run dev`, open the dashboard: the top focus prop shows a green `+28.5` edge chip with a tooltip reading `edge +28.5 pts · breakeven 54% · Underdog`; rows without edge show a faint `—`.

- [ ] **Step 4: Run the full dashboard suite**

Run: `npx vitest run`
Expected: PASS (existing 11 + the new format test)

- [ ] **Step 5: Commit**

```bash
git add dashboard/components/PropRow.tsx dashboard/fixtures/sample_board.json
git commit
```
Message: `feat(dashboard): show betting edge on prop rows`

---

## Out of scope (deferred to later builds)
- **Airtable field write** of the odds/edge snapshot → **Build ② (ledger)**, where real bets are recorded. (Edge already rides in the reasoning-packet `meta` from Task 6, so it isn't lost at pick time.)
- **Entry/slip-size optimization, Flex partials, single-bet book odds (Fliff/Rebet/Onyx)** → **Build ③ (routing)**.
- **PrizePicks demon/goblin numeric pricing** → Build ③.

---

## Self-Review

**1. Spec coverage:**
- Core metric `edge = my_P − breakeven` → Tasks 1, 4. ✓
- Underdog real odds recovered (per-side) → Task 2. ✓
- PrizePicks flat -122 (mult 1.0) → Task 1 (`PP_BASE`) + Task 4 (`pp` branch). ✓
- DFS breakeven from efficient slip × payout_multiplier → Task 1. ✓
- Per-platform attach + best-edge selection + sort by edge → Tasks 4, 5. ✓
- Coverage boundary (edge only where price + projection exist; unprojectable → null; unpriced side → no edge) → Tasks 4, 5. ✓
- Dashboard surfaces breakeven/my_P/edge, restrained, edge as sort signal, reference-only line → Tasks 7–9. ✓
- Snapshot edge with picks → Task 6 (reasoning packet `meta`); Airtable write explicitly deferred to Build ②. ✓
- `american_to_implied` retained for single-bet books → Task 1. ✓

**2. Placeholder scan:** No TBD/TODO; every code/test step shows complete content. ✓

**3. Type/name consistency:** `efficient_base_decimal`, `UD_BASE`, `PP_BASE`, `dfs_breakeven`, `american_to_implied`, `compute_edge` (Task 1) are used identically in Task 4. `edge_block` returns `{my_p, side, best, by_platform}` — consumed with those exact keys in Tasks 5, 6, 9. `normalize_prop(..., odds=)` (Task 2) matches the `odds`/`odds_by_platform` reads in Tasks 3, 4. TS `Edge`/`PlatformEdge` (Task 7) match `prop.edge.best.{edge,breakeven,platform}` usage in Task 9. ✓
