# Cross-App EV Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire the cross-app probability-source hierarchy (sharp → anchor-grade app → soft consensus) into Feed 2, add CS2/LoL/soccer league entries + alias vocabulary, and run the 8-app recon — so per-app adapter PRs afterward only add an adapter module + a registry entry.

**Architecture:** Extends `edge/ev.py`'s existing consensus/ev_rows join with an ordered list of app-tier markets that are consulted only when the sharp path yields no actionable row. A new pure module `edge/anchor.py` holds the sharpness test and self-exclusion math; a new `edge/apps.py` registry describes each app's pricing model. The MLB sharp path is guarded byte-identical by a golden fixture committed before any ev.py change.

**Tech Stack:** Python 3.14 stdlib only (no scipy — see lines.py precedent), pytest; Next.js/TypeScript + vitest for the dashboard task.

**Spec:** `docs/superpowers/specs/2026-07-11-the-edge-apps-crossapp-ev-design.md`

## Global Constraints

- MLB/WNBA/tennis sharp-anchored `ev_rows` output must be **byte-identical** before/after (golden fixture, Task 1). Sharp-path rows never gain new fields.
- Soft-consensus tier requires **≥ 2 contributing apps excluding the bet target** (`SOFT_MIN_BOOKS = 2`); a target app's own price never feeds its anchor.
- Sharpness test: **median |p_app − p_sharp| < 0.015 across ≥ 50 overlapping two-sided props** ⇒ anchor-grade (both constants tunable config in `edge/anchor.py`).
- Tier alert floors: sharp 0.03 (existing `HIGHLIGHT_EDGE`), anchor_app 0.04, soft 0.05 (`TIER_HIGHLIGHT` in ev.py).
- New league entries ship `enabled: False` (grading-source gate per spec) — pattern-match the existing NFL/NBA/NHL pre-wired rows in `edge/leagues.py`.
- Platform strings are canonical: an app's `platform` value in props, its `book` value in app book rows, and its `edge/apps.py` registry key are the **same string**.
- Adapters and sources are never fatal: fail-soft per league via the existing `_pull_into` envelope pattern.
- Run tests with `python -m pytest tests -q` from the repo root (real python: `AppData\Local\Python\pythoncore-3.14-64`).
- Branch → PR per phase (reversible-by-default): Tasks 1–7 on `feat/crossapp-ev-foundation`; Task 8 on `feat/crossapp-dashboard`; Task 9 output on `docs/app-recon`.
- Commit after every task (message given per task).

## File Structure

| File | Responsibility |
|---|---|
| `edge/apps.py` (new) | Registry of the 8 apps: pricing kind, role (target/anchor), enablement |
| `edge/anchor.py` (new) | Pure math: sharpness test, self-exclusion, app-props → book-rows conversion |
| `edge/ev.py` (modify) | `consensus(keep_by_book=)`, registry-driven `_breakevens`, tiered `ev_rows` |
| `edge/ev_run_cli.py` (modify) | Build tier markets from app odds in `build_board` |
| `edge/leagues.py` (modify) | `cs2`, `lol`, `soccer` entries (disabled, recon-gated ids) |
| `edge/sources.py` (modify) | Esports + soccer `STAT_ALIASES` |
| `edge/recon_sharpness_cli.py` (new) | CLI: sharpness-test captured app prices vs live sharp consensus |
| `tests/test_ev_regression.py` (new) | Golden byte-identical guard |
| `tests/test_apps.py`, `tests/test_anchor.py` (new) | Registry + anchor math tests |
| `dashboard/lib/evBoard.ts`, `dashboard/components/MarketEv.tsx` (modify) | anchor-tier badge |
| `docs/recon/2026-07-12-app-recon.md` (new) | Recon report, go/no-go per app |

---

### Task 1: Golden MLB regression fixture

**Files:**
- Create: `tests/test_ev_regression.py`
- Create: `tests/fixtures/ev_golden.json` (generated, committed)

**Interfaces:**
- Consumes: current `edge.ev.consensus`, `edge.ev.ev_rows` (unmodified).
- Produces: a committed fixture later tasks must keep passing. Test name: `test_ev_rows_golden_unchanged`.

- [ ] **Step 1: Write the generator+test file**

```python
"""Golden guard: ev_rows on a rich fixed scenario must stay byte-identical while
the cross-app tier machinery lands. Regenerate ONLY on a deliberate, reviewed
behavior change: python -m tests.test_ev_regression"""
import json
import os

from edge.ev import consensus, ev_rows

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "ev_golden.json")

# Exercises: two-sided consensus, one-sided fallback, exact match both platforms,
# line-gap translation, informational row, unmatched, no-breakeven exact match.
BOOK_ROWS = [
    {"book": "pinnacle", "player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "over_american": -120, "under_american": 100},
    {"book": "fanduel", "player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "over_american": -118, "under_american": -102},
    {"book": "fanduel", "player": "Juan Soto", "prop_type": "Total Bases", "line": 1.5, "over_american": -140, "under_american": 110},
    {"book": "pinnacle", "player": "Juan Soto", "prop_type": "Total Bases", "line": 2.5, "over_american": 150, "under_american": -190},
    {"book": "dk", "player": "Aaron Judge", "prop_type": "Home Runs", "line": 0.5, "over_american": 210, "under_american": None},
    # 5+ two-sided dk rows so dk earns a measured overround for the one-sided row above
    {"book": "dk", "player": "P1", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
    {"book": "dk", "player": "P2", "prop_type": "Hits", "line": 0.5, "over_american": -145, "under_american": 115},
    {"book": "dk", "player": "P3", "prop_type": "Hits", "line": 0.5, "over_american": -155, "under_american": 125},
    {"book": "dk", "player": "P4", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
    {"book": "dk", "player": "P5", "prop_type": "Hits", "line": 0.5, "over_american": -150, "under_american": 120},
]
DFS_PROPS = [
    {"player": "Shota Imanaga", "prop_type": "Strikeouts", "line": 6.5, "platforms": ["PrizePicks", "Underdog"],
     "odds_by_platform": {"PrizePicks": None, "Underdog": {"over": {"american": -110, "multiplier": 1.0}, "under": {"american": -130, "multiplier": 0.9}}}, "league": "mlb"},
    {"player": "Juan Soto", "prop_type": "Total Bases", "line": 1.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},
    {"player": "Juan Soto", "prop_type": "Total Bases", "line": 3.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},          # line-gap from 1.5/2.5
    {"player": "Aaron Judge", "prop_type": "Home Runs", "line": 0.5, "platforms": ["Underdog"],
     "odds_by_platform": {"Underdog": {"over": {"american": 200, "multiplier": 1.2}, "under": {"american": None, "multiplier": None}}}, "league": "mlb"},
    {"player": "Nobody Priced", "prop_type": "Hits", "line": 1.5, "platforms": ["PrizePicks"],
     "odds_by_platform": {"PrizePicks": None}, "league": "mlb"},          # unmatched
]


def _run():
    market = consensus(BOOK_ROWS)
    rows, unmatched = ev_rows(DFS_PROPS, market)
    return {"rows": rows, "unmatched": unmatched}


def test_ev_rows_golden_unchanged():
    with open(FIXTURE, encoding="utf-8") as f:
        golden = json.load(f)
    assert json.dumps(_run(), sort_keys=True) == json.dumps(golden, sort_keys=True)


if __name__ == "__main__":   # regeneration entry point
    with open(FIXTURE, "w", encoding="utf-8") as f:
        json.dump(_run(), f, indent=1, sort_keys=True)
    print("regenerated", FIXTURE)
```

- [ ] **Step 2: Generate the fixture from CURRENT code**

Run: `python -m tests.test_ev_regression`
Expected: `regenerated tests\fixtures\ev_golden.json` (file appears, non-empty `rows`)

- [ ] **Step 3: Run the test**

Run: `python -m pytest tests/test_ev_regression.py -v`
Expected: PASS (1 passed)

- [ ] **Step 4: Sanity-check the fixture content**

Open `tests/fixtures/ev_golden.json`; confirm it contains ≥ 4 rows including one with `"line_gap": true`, one with `"one_sided": true`, one informational (`"side": null`), and `"unmatched": 1`. If the line-gap row is missing, the Soto 3.5 translation was rejected — acceptable only if an informational row for it exists instead.

- [ ] **Step 5: Commit**

```bash
git checkout -b feat/crossapp-ev-foundation
git add tests/test_ev_regression.py tests/fixtures/ev_golden.json
git commit -m "test(ev): golden regression fixture guarding the sharp path"
```

---

### Task 2: App registry (`edge/apps.py`)

**Files:**
- Create: `edge/apps.py`
- Create: `tests/test_apps.py`

**Interfaces:**
- Produces: `APPS: dict[str, dict]`, `target_apps() -> dict`, `anchor_apps() -> dict`. Registry value schema (all keys required unless noted): `{"kind": "pickem"|"sportsbook", "role": "target"|"anchor", "enabled": bool, "base_decimal": float (pickem only), "flat_multiplier": float|None (pickem only), "local_only": bool}`. Task 3+ consumes `APPS` in `_breakevens`; per-app PRs add entries.

- [ ] **Step 1: Write failing tests**

```python
"""edge/apps.py registry tests."""
from edge import apps


def test_registry_starts_empty():
    assert apps.APPS == {}
    assert apps.target_apps() == {}
    assert apps.anchor_apps() == {}


def test_helpers_filter_by_role_and_enabled():
    fake = {
        "fliff": {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True},
        "prophetx": {"kind": "sportsbook", "role": "anchor", "enabled": True, "local_only": True},
        "rebet": {"kind": "sportsbook", "role": "target", "enabled": False, "local_only": True},
    }
    assert set(apps.target_apps(fake)) == {"fliff"}
    assert set(apps.anchor_apps(fake)) == {"prophetx"}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_apps.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.apps'`

- [ ] **Step 3: Implement `edge/apps.py`**

```python
"""Registry of soft/DFS prop apps beyond PrizePicks/Underdog (Rebet, ParlayPlay,
OnyxOdds, Fliff, Boom Fantasy, Sleeper, ProphetX, HotStreak). Empty until recon
(docs/recon/) delivers per-app go/no-go; each per-app PR then adds ONE entry here
plus its edge/data/<app>.py adapter.

Entry schema:
  kind: 'pickem' (slip-multiplier payout -> breakeven via odds.dfs_breakeven with
        base_decimal + per-pick multiplier or flat_multiplier) |
        'sportsbook' (per-pick American prices -> breakeven via american_to_implied)
  role: 'target' (bettable; its prices NEVER feed its own anchor) |
        'anchor' (failed the spec's not-sharp test, e.g. an exchange: probability
        source only, never a bet target)
  enabled: master switch; disabled entries are invisible to the engine
  local_only: True when lines need a logged-in browser (DK/Camoufox pattern)
  base_decimal / flat_multiplier: pickem payout shape (see edge/odds.py)

The registry key IS the canonical platform string used in props ('fliff' etc.)."""


APPS = {}


def target_apps(registry=None):
    r = APPS if registry is None else registry
    return {k: v for k, v in r.items() if v.get("enabled") and v.get("role") == "target"}


def anchor_apps(registry=None):
    r = APPS if registry is None else registry
    return {k: v for k, v in r.items() if v.get("enabled") and v.get("role") == "anchor"}
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_apps.py -v`
Expected: PASS (2 passed)

- [ ] **Step 5: Commit**

```bash
git add edge/apps.py tests/test_apps.py
git commit -m "feat(apps): registry scaffold for the 8 recon-gated prop apps"
```

---

### Task 3: `consensus(keep_by_book=True)`

**Files:**
- Modify: `edge/ev.py:57-83` (`consensus`)
- Test: `tests/test_ev.py` (append)

**Interfaces:**
- Consumes: existing `consensus` internals.
- Produces: `consensus(book_rows, keep_by_book=False)`; when True, every entry gains `"by_book": {book: p_over}` (two-sided and one-sided alike). Default False output is unchanged. Task 4's `exclude_book` and Task 6's tier construction rely on `by_book`.

- [ ] **Step 1: Append failing tests to `tests/test_ev.py`**

```python
def test_consensus_keep_by_book_records_per_book_probs():
    rows = [
        {"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5, "over_american": -150, "under_american": 120},
        {"book": "rebet", "player": "A", "prop_type": "Shots", "line": 1.5, "over_american": -140, "under_american": 110},
    ]
    m = consensus(rows, keep_by_book=True)
    entry = m[(pick_key("A", "Shots"), 1.5)]
    assert set(entry["by_book"]) == {"fliff", "rebet"}
    assert abs(sum(entry["by_book"].values()) / 2 - entry["p_over"]) < 1e-12


def test_consensus_default_output_has_no_by_book():
    rows = [{"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5,
             "over_american": -150, "under_american": 120}]
    m = consensus(rows)
    assert "by_book" not in m[(pick_key("A", "Shots"), 1.5)]
```

(Add `from edge.clv import pick_key` to the test file's imports if not present.)

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_ev.py -k by_book -v`
Expected: FAIL — `TypeError: consensus() got an unexpected keyword argument 'keep_by_book'`

- [ ] **Step 3: Implement**

In `edge/ev.py`, change the `consensus` signature and the two output loops:

```python
def consensus(book_rows, keep_by_book=False):
    """... (existing docstring; append:) keep_by_book=True additionally records
    each contributing book's own devigged estimate under 'by_book' — required by
    the app tiers' self-exclusion (edge.anchor.exclude_book), never emitted on
    the sharp path."""
    overrounds = _book_overrounds(book_rows)
    two_sided, one_sided = {}, {}
    for r in book_rows:
        key = (pick_key(r["player"], r["prop_type"]), float(r["line"]))
        p = devig_pair(r.get("over_american"), r.get("under_american"))
        if p is not None:
            two_sided.setdefault(key, []).append((r["book"], p))
            continue
        est = _devig_one_sided(r.get("over_american"), r.get("under_american"),
                               overrounds.get(r["book"], DEFAULT_OVERROUND))
        if est is not None:
            one_sided.setdefault(key, []).append((r["book"], est))
    out = {}
    for k, v in two_sided.items():
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v)}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    for k, v in one_sided.items():
        if k in out:   # a two-sided price exists for this exact line — trust it, drop the estimate
            continue
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v), "one_sided": True}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    return out
```

- [ ] **Step 4: Run the full ev suite + golden guard**

Run: `python -m pytest tests/test_ev.py tests/test_ev_regression.py -v`
Expected: all PASS (golden untouched — default path emits no `by_book`)

- [ ] **Step 5: Commit**

```bash
git add edge/ev.py tests/test_ev.py
git commit -m "feat(ev): consensus keep_by_book for app-tier self-exclusion"
```

---

### Task 4: `edge/anchor.py` — sharpness test, self-exclusion, app book rows

**Files:**
- Create: `edge/anchor.py`
- Create: `tests/test_anchor.py`

**Interfaces:**
- Consumes: consensus-entry dicts (`{"p_over", "books", "by_book"}`).
- Produces (Task 5/6/9 rely on these exact names):
  - `SHARPNESS_GAP = 0.015`, `SHARPNESS_MIN_N = 50`, `SOFT_MIN_BOOKS = 2`
  - `sharpness_report(app_market, sharp_market) -> {"n": int, "median_gap": float|None, "anchor_grade": bool}`
  - `exclude_book(entry, book) -> entry|None` (None when < SOFT_MIN_BOOKS remain)
  - `app_book_rows(dfs_props) -> list[book_row]` (deduped DFS entries → consensus-ready rows from `odds_by_platform` American prices)

- [ ] **Step 1: Write failing tests (`tests/test_anchor.py`)**

```python
"""Pure math for the cross-app probability tiers."""
from edge.anchor import (SHARPNESS_MIN_N, app_book_rows, exclude_book,
                         sharpness_report)


def _entry(by_book):
    ps = list(by_book.values())
    return {"p_over": sum(ps) / len(ps), "books": sorted(by_book), "by_book": by_book}


def test_exclude_book_recomputes_without_target():
    e = _entry({"fliff": 0.60, "rebet": 0.50, "onyxodds": 0.55})
    out = exclude_book(e, "fliff")
    assert out["books"] == ["onyxodds", "rebet"]
    assert abs(out["p_over"] - 0.525) < 1e-12


def test_exclude_book_returns_none_below_min_books():
    assert exclude_book(_entry({"fliff": 0.60, "rebet": 0.50}), "fliff") is None
    assert exclude_book({"p_over": 0.6, "books": ["fliff"]}, "rebet") is None  # no by_book


def test_sharpness_report_thresholds():
    sharp = {("k%d" % i, 1.5): {"p_over": 0.55, "books": ["pinnacle"]} for i in range(SHARPNESS_MIN_N)}
    close = {k: {"p_over": 0.556, "books": ["prophetx"], "by_book": {"prophetx": 0.556}} for k in sharp}
    far = {k: {"p_over": 0.60, "books": ["fliff"], "by_book": {"fliff": 0.60}} for k in sharp}
    assert sharpness_report(close, sharp)["anchor_grade"] is True
    assert sharpness_report(far, sharp)["anchor_grade"] is False
    thin = dict(list(close.items())[: SHARPNESS_MIN_N - 1])
    assert sharpness_report(thin, sharp) == {"n": SHARPNESS_MIN_N - 1, "median_gap": 0.006, "anchor_grade": False}


def test_sharpness_ignores_one_sided_rows():
    sharp = {("k", 1.5): {"p_over": 0.55, "books": ["pinnacle"], "one_sided": True}}
    app = {("k", 1.5): {"p_over": 0.55, "books": ["prophetx"]}}
    assert sharpness_report(app, sharp)["n"] == 0


def test_app_book_rows_extracts_american_prices():
    props = [{"player": "A", "prop_type": "Shots", "line": 1.5,
              "platforms": ["PrizePicks", "fliff"],
              "odds_by_platform": {
                  "PrizePicks": None,
                  "fliff": {"over": {"american": -150}, "under": {"american": 120}}}}]
    rows = app_book_rows(props)
    assert rows == [{"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5,
                     "over_american": -150, "under_american": 120}]
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_anchor.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.anchor'`

- [ ] **Step 3: Implement `edge/anchor.py`**

```python
"""Cross-app probability tiers: pure math only (network lives in the runners).

Spec (docs/superpowers/specs/2026-07-11-the-edge-apps-crossapp-ev-design.md):
sharp devig is always preferred; an app that prices like the sharp consensus is
ANCHOR-GRADE (probability source, never a bet target); everything else can only
form a SOFT consensus that excludes the bet target's own price."""
from statistics import median

SHARPNESS_GAP = 0.015    # median |p_app - p_sharp| below this -> anchor-grade
SHARPNESS_MIN_N = 50     # overlapping two-sided props required to trust the test
SOFT_MIN_BOOKS = 2       # apps (excluding the target) a soft consensus needs


def sharpness_report(app_market, sharp_market):
    """Overlapping two-sided (key, line) entries -> the spec's sharpness verdict.
    One-sided rows on EITHER side are excluded — the test compares real devigs."""
    gaps = [abs(app_market[k]["p_over"] - sharp_market[k]["p_over"])
            for k in app_market.keys() & sharp_market.keys()
            if not app_market[k].get("one_sided") and not sharp_market[k].get("one_sided")]
    n = len(gaps)
    med = round(median(gaps), 6) if gaps else None
    return {"n": n, "median_gap": med,
            "anchor_grade": bool(n >= SHARPNESS_MIN_N and med is not None and med < SHARPNESS_GAP)}


def exclude_book(entry, book):
    """A by_book consensus entry minus one book's contribution, or None when
    fewer than SOFT_MIN_BOOKS remain (no self-referential edge, ever)."""
    rest = {b: p for b, p in (entry.get("by_book") or {}).items() if b != book}
    if len(rest) < SOFT_MIN_BOOKS:
        return None
    return {**entry, "p_over": sum(rest.values()) / len(rest), "books": sorted(rest),
            "by_book": rest}


def app_book_rows(dfs_props):
    """Deduped DFS entries (sources.dedupe_props shape) -> consensus() book rows,
    one per platform carrying an American price on either side. Platforms without
    odds (PrizePicks flat) contribute nothing — they are targets, not sources."""
    rows = []
    for p in dfs_props:
        for platform, odds in (p.get("odds_by_platform") or {}).items():
            if not odds:
                continue
            oa = (odds.get("over") or {}).get("american")
            ua = (odds.get("under") or {}).get("american")
            if oa is None and ua is None:
                continue
            rows.append({"book": platform, "player": p["player"],
                         "prop_type": p["prop_type"], "line": float(p["line"]),
                         "over_american": oa, "under_american": ua})
    return rows
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_anchor.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```bash
git add edge/anchor.py tests/test_anchor.py
git commit -m "feat(anchor): sharpness test + soft-consensus self-exclusion math"
```

---

### Task 5: Tiered `ev_rows` + registry breakevens + tier thresholds

**Files:**
- Modify: `edge/ev.py` (`_breakevens`, `ev_rows`, new `_app_tier_row`/`_soft_row`, `TIER_HIGHLIGHT`)
- Test: `tests/test_ev.py` (append)

**Interfaces:**
- Consumes: `edge.apps.APPS`, `edge.anchor.exclude_book`.
- Produces: `ev_rows(dfs_props, market, app_markets=None)` where `app_markets` is an ordered `[(tier_name, market_dict), ...]` (`"anchor_app"` before `"soft"`); app-tier rows carry `"anchor_tier"`; `TIER_HIGHLIGHT = {"sharp": 0.03, "anchor_app": 0.04, "soft": 0.05}`. Task 6 and the dashboard (Task 8) rely on `anchor_tier` and `TIER_HIGHLIGHT` exactly as named.

- [ ] **Step 1: Append failing tests to `tests/test_ev.py`**

```python
from edge.ev import TIER_HIGHLIGHT


def _app_entry(by_book):
    ps = list(by_book.values())
    return {"p_over": sum(ps) / len(ps), "books": sorted(by_book), "by_book": by_book}


def _pp_prop(**kw):
    base = {"player": "A", "prop_type": "Shots", "line": 1.5,
            "platforms": ["PrizePicks"], "odds_by_platform": {"PrizePicks": None}}
    base.update(kw)
    return base


def test_soft_tier_excludes_target_and_tags_tier():
    key = (pick_key("A", "Shots"), 1.5)
    soft = {key: _app_entry({"fliff": 0.62, "rebet": 0.60, "onyxodds": 0.58})}
    prop = {"player": "A", "prop_type": "Shots", "line": 1.5,
            "platforms": ["fliff"],
            "odds_by_platform": {"fliff": {"over": {"american": 120}, "under": {"american": -150}}}}
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        rows, unmatched = ev_rows([prop], {}, app_markets=[("soft", soft)])
    finally:
        apps.APPS.clear()
    assert unmatched == 0 and len(rows) == 1
    r = rows[0]
    assert r["anchor_tier"] == "soft"
    assert r["books"] == ["onyxodds", "rebet"]          # fliff's own price excluded
    assert abs(r["consensus_p"] - 0.59) < 1e-9          # (0.60+0.58)/2, over side
    assert r["side"] == "over"                          # +120 breakeven .4545 < .59


def test_soft_tier_yields_nothing_when_only_target_prices_it():
    key = (pick_key("A", "Shots"), 1.5)
    soft = {key: _app_entry({"fliff": 0.62, "rebet": 0.60})}
    prop = {"player": "A", "prop_type": "Shots", "line": 1.5, "platforms": ["fliff"],
            "odds_by_platform": {"fliff": {"over": {"american": 120}, "under": {"american": -150}}}}
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        rows, unmatched = ev_rows([prop], {}, app_markets=[("soft", soft)])
    finally:
        apps.APPS.clear()
    assert rows == [] and unmatched == 1                # exclusion left 1 book < SOFT_MIN_BOOKS


def test_anchor_tier_used_only_when_sharp_has_no_data_for_key():
    sharp_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Shots", "line": 1.5,
                   "over_american": -120, "under_american": 100}]
    market = consensus(sharp_rows)
    key = (pick_key("A", "Shots"), 1.5)
    anchor = {key: _app_entry({"prophetx": 0.99})}      # would dominate if consulted
    rows, _ = ev_rows([_pp_prop()], market, app_markets=[("anchor_app", anchor)])
    assert "anchor_tier" not in rows[0]                 # sharp exact wins; no tier tag


def test_sharp_rows_never_gain_anchor_tier_field():
    sharp_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Shots", "line": 1.5,
                   "over_american": -120, "under_american": 100}]
    rows, _ = ev_rows([_pp_prop()], consensus(sharp_rows))
    assert "anchor_tier" not in rows[0]


def test_sportsbook_app_breakevens_use_its_own_prices():
    from edge.ev import _breakevens
    import edge.apps as apps
    apps.APPS["fliff"] = {"kind": "sportsbook", "role": "target", "enabled": True, "local_only": True}
    try:
        bes = _breakevens({"platforms": ["fliff"],
                           "odds_by_platform": {"fliff": {"over": {"american": 120},
                                                          "under": {"american": -150}}}})
    finally:
        apps.APPS.clear()
    assert any(p == "fliff" and s == "over" and abs(b - 100.0 / 220.0) < 1e-12 for p, s, b in bes)
    assert any(p == "fliff" and s == "under" and abs(b - 150.0 / 250.0) < 1e-12 for p, s, b in bes)


def test_tier_highlight_floors():
    assert TIER_HIGHLIGHT == {"sharp": 0.03, "anchor_app": 0.04, "soft": 0.05}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_ev.py -k "soft_tier or anchor_tier or sportsbook_app or tier_highlight" -v`
Expected: FAIL — `ImportError` (TIER_HIGHLIGHT) then signature errors

- [ ] **Step 3: Implement in `edge/ev.py`**

Add imports and constants near the top:

```python
from edge.anchor import exclude_book
from edge.apps import APPS

TIER_HIGHLIGHT = {"sharp": HIGHLIGHT_EDGE, "anchor_app": 0.04, "soft": 0.05}
```

Extend `_breakevens` (after the existing `elif "underdog"` branch):

```python
        elif name in APPS and APPS[name].get("enabled"):
            cfg = APPS[name]
            if cfg.get("role") == "anchor":
                continue        # anchor-grade apps are never bet targets
            if cfg["kind"] == "sportsbook":
                for side in ("over", "under"):
                    am = ((odds or {}).get(side) or {}).get("american")
                    if am is not None:
                        out.append((platform, side, american_to_implied(am)))
            elif cfg["kind"] == "pickem":
                for side in ("over", "under"):
                    mult = ((odds or {}).get(side) or {}).get("multiplier") or cfg.get("flat_multiplier")
                    if mult:
                        out.append((platform, side, dfs_breakeven(cfg["base_decimal"], mult)))
```

Replace `ev_rows` with the tiered version (sharp branch order preserved verbatim — the golden test is the referee):

```python
def _index_market(market):
    by_key = {}
    for (key, line), entry in market.items():
        by_key.setdefault(key, {})[line] = entry
    return by_key


def ev_rows(dfs_props, market, app_markets=None):
    """DFS props x tiered markets -> (rows, unmatched_count). The sharp market is
    always consulted first, exactly as before (byte-identical with app_markets=None,
    guarded by tests/test_ev_regression.py). App tiers — ordered [(tier, market)],
    'anchor_app' before 'soft' — are consulted ONLY when the sharp path produced no
    actionable row for the prop's key. anchor_app gets the full exact + line-gap
    treatment; soft is exact-line only, priced per candidate platform with that
    platform's own contribution excluded (edge.anchor.exclude_book). App-tier rows
    carry anchor_tier for the dashboard's TIER_HIGHLIGHT floors."""
    by_key = _index_market(market)
    tier_idx = [(t, _index_market(m)) for t, m in (app_markets or [])]
    rows, unmatched = [], 0
    for p in dfs_props:
        key = pick_key(p["player"], p["prop_type"])
        lines = by_key.get(key)
        base = {"player": p["player"], "prop_type": p["prop_type"], "line": p["line"]}
        if p.get("league"):
            base["league"] = p["league"]
        emitted = False
        if lines:
            exact = lines.get(float(p["line"]))
            if exact is not None:
                extra = {"books": exact["books"], "line_match": True, "book_line": p["line"]}
                if exact.get("one_sided"):
                    extra["one_sided"] = True
                best = _best_side_row(base, exact["p_over"], _breakevens(p), extra)
                if best:
                    rows.append(best)
                emitted = True   # sharp exact consumed the prop (row or silent no-breakeven drop)
            else:
                gap = _line_gap_row(base, p, lines)
                if gap:
                    rows.append(gap)
                    emitted = True
        if not emitted:
            app_row = _app_tier_row(base, key, p, tier_idx)
            if app_row:
                rows.append(app_row)
                emitted = True
        if not emitted:
            if lines:
                rows.append({**base, "side": None, "dfs_platform": (p.get("platforms") or [None])[0],
                             "dfs_breakeven": None, "consensus_p": None, "market_edge": None,
                             "books": next(iter(lines.values()))["books"],
                             "line_match": False, "book_line": sorted(lines)[0]})
            else:
                unmatched += 1
    rows.sort(key=lambda r: (r["line_match"], r["market_edge"] or -9), reverse=True)
    return rows, unmatched


def _app_tier_row(base, key, p, tier_idx):
    """First actionable row from the ordered app tiers, or None."""
    for tier, idx in tier_idx:
        lines = idx.get(key)
        if not lines:
            continue
        exact = lines.get(float(p["line"]))
        if tier == "soft":
            if exact is None:
                continue        # soft tier: exact line only (spec: too weak to extrapolate)
            row = _soft_row(base, p, exact)
        elif exact is not None:
            extra = {"books": exact["books"], "line_match": True,
                     "book_line": p["line"], "anchor_tier": tier}
            if exact.get("one_sided"):
                extra["one_sided"] = True
            row = _best_side_row(base, exact["p_over"], _breakevens(p), extra)
        else:
            row = _line_gap_row(base, p, lines)
            if row:
                row["anchor_tier"] = tier
        if row:
            return row
    return None


def _soft_row(base, p, exact):
    """Exact-line soft-consensus row: every candidate (platform, side) is priced
    against the consensus WITHOUT that platform's own contribution."""
    best, best_edge = None, None
    for platform, side, be in _breakevens(p):
        entry = exclude_book(exact, platform)
        if entry is None:
            continue
        cp = entry["p_over"] if side == "over" else 1.0 - entry["p_over"]
        edge = cp - be
        if best_edge is None or edge > best_edge:
            best_edge = edge
            cp_r, be_r = round(cp, 4), round(be, 4)
            best = {**base, "side": side, "dfs_platform": platform,
                    "dfs_breakeven": be_r, "consensus_p": cp_r,
                    "market_edge": round(cp_r - be_r, 4), "books": entry["books"],
                    "line_match": True, "book_line": p["line"], "anchor_tier": "soft"}
    return best
```

- [ ] **Step 4: Run the full suite including the golden guard**

Run: `python -m pytest tests/test_ev.py tests/test_ev_regression.py tests/test_ev_run_cli.py -v`
Expected: all PASS. If `test_ev_rows_golden_unchanged` fails, the sharp branch order drifted — fix ev.py, never the fixture.

- [ ] **Step 5: Commit**

```bash
git add edge/ev.py tests/test_ev.py
git commit -m "feat(ev): tiered probability sources (sharp -> anchor app -> soft consensus)"
```

---

### Task 6: Wire tiers into `build_board`

**Files:**
- Modify: `edge/ev_run_cli.py:136-145` (inside the league loop)
- Test: `tests/test_ev_run_cli.py` (append)

**Interfaces:**
- Consumes: `edge.anchor.app_book_rows`, `edge.apps.anchor_apps`, `consensus(keep_by_book=True)`, `ev_rows(app_markets=)`.
- Produces: per-league tier construction from whatever app odds ride the DFS board. With today's boards (UD odds only, no registry apps) the tiers resolve to no additional rows — asserted by test.

- [ ] **Step 1: Append failing test to `tests/test_ev_run_cli.py`**

```python
def test_build_board_tiers_are_noop_with_single_priced_app(monkeypatch):
    """UD is today's only per-pick-priced platform: soft consensus can never
    reach SOFT_MIN_BOOKS after self-exclusion, so the board must be identical
    to the pre-tier engine's output for the same inputs."""
    from edge import ev_run_cli as cli
    leagues = [("mlb", {"pinnacle_league": 1, "pp_league_id": "2", "ud_sport_id": "MLB",
                        "mlb_team_names": True,
                        "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                               "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A", "prop_type": "Strikeouts", "line": 6.5,
                  "over_american": -120, "under_american": 100}]
    ud_props = [{"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "Underdog",
                 "team": None, "opponent": None,
                 "odds": {"over": {"american": -110, "multiplier": 1.0},
                          "under": {"american": -130, "multiplier": 0.9}}}]
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: [], ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: ud_props,
        pacing_s=0, now_fn=lambda: "T")
    assert failing == []
    assert len(env["props"]) == 1
    assert "anchor_tier" not in env["props"][0]
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_ev_run_cli.py -k noop_with_single -v`
Expected: FAIL only if signature/imports missing — if it PASSES before the change, that is fine (it is a characterization test); still add the implementation below so tiers actually flow.

- [ ] **Step 3: Implement in `edge/ev_run_cli.py`**

Add imports:

```python
from edge.anchor import app_book_rows
from edge.apps import anchor_apps
```

Replace the two join lines inside the league loop (`market = consensus(book_rows)` / `rows_k, unmatched_k = ev_rows(dfs, market)`) with:

```python
        market = consensus(book_rows)
        dfs = dedupe_props(merge_boards(pp_props, ud_props))
        # Cross-app tiers: any platform carrying per-pick American prices feeds a
        # by_book consensus. anchor_app = registry anchor-grade apps only; soft =
        # every priced app (self-exclusion happens at row time in ev_rows).
        priced = app_book_rows(dfs)
        tiers = []
        anchor_names = set(anchor_apps())
        anchor_rows = [r for r in priced if r["book"] in anchor_names]
        if anchor_rows:
            tiers.append(("anchor_app", consensus(anchor_rows, keep_by_book=True)))
        if priced:
            tiers.append(("soft", consensus(priced, keep_by_book=True)))
        rows_k, unmatched_k = ev_rows(dfs, market, app_markets=tiers or None)
```

(The existing `dfs = dedupe_props(...)` line moves up as shown — do not duplicate it.)

- [ ] **Step 4: Run the runner suites**

Run: `python -m pytest tests/test_ev_run_cli.py tests/test_ev_run_local.py tests/test_ev_regression.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add edge/ev_run_cli.py tests/test_ev_run_cli.py
git commit -m "feat(ev): build per-league app tiers from priced boards"
```

---

### Task 7: League entries + stat aliases for CS2 / LoL / soccer

**Files:**
- Modify: `edge/leagues.py:45` (before the closing brace)
- Modify: `edge/sources.py:78` (inside STAT_ALIASES, before the closing brace)
- Test: `tests/test_leagues.py`, `tests/test_ev.py` or the sources test file (append)

**Interfaces:**
- Produces: `LEAGUES["cs2"|"lol"|"soccer"]` (all `enabled: False`); canonical prop types `"Kills (Maps 1-2)"`, `"Headshots (Maps 1-2)"`, `"Assists (Maps 1-2)"`, `"CS (Maps 1-2)"`, `"Fantasy Points (Maps 1-2)"`, `"Shots"`, `"Shots On Target"`, `"Passes Attempted"`, `"Tackles"`, `"Goals"`, `"Goals+Assists"`, `"Shots Assisted"`, `"Goalkeeper Saves"`, `"Clearances"`.

- [ ] **Step 1: Append failing tests**

To `tests/test_leagues.py`:

```python
def test_new_sport_entries_are_prewired_disabled():
    from edge.leagues import LEAGUES, in_season
    from datetime import date
    for key in ("cs2", "lol", "soccer"):
        cfg = LEAGUES[key]
        assert cfg["enabled"] is False          # grading-source gate (spec)
        assert in_season(cfg, date(2026, 7, 12))  # year-round seasons
        assert cfg["mlb_team_names"] is False
```

To the sources tests (same file that already tests `canonical_stat`; if none exists, create `tests/test_sources_aliases.py`):

```python
def test_esports_and_soccer_aliases():
    from edge.sources import canonical_stat
    assert canonical_stat("MAPS 1-2 Kills") == "Kills (Maps 1-2)"
    assert canonical_stat("kills on maps 1-2") == "Kills (Maps 1-2)"
    assert canonical_stat("Shots On Goal") == "Shots On Target"
    assert canonical_stat("passes") == "Passes Attempted"
    assert canonical_stat("Goalie Saves") == "Goalkeeper Saves"
    assert canonical_stat("assists") == "Assists"   # unchanged WNBA mapping
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_leagues.py -k prewired -v`
Expected: FAIL — `KeyError: 'cs2'`

- [ ] **Step 3: Add league entries**

Append inside `LEAGUES` in `edge/leagues.py` (after the `nhl` entry), following the pre-wired-disabled precedent above it:

```python
    # Cross-app-EV sports (spec 2026-07-11): enabled flips ONLY when the league's
    # grading source is wired (soccer: ESPN site.api; lol: Oracle's Elixir/Leaguepedia;
    # cs2: bo3.gg — see docs/research/2026-07-11-projection-predictors.md §build order).
    # None ids are recon-gated (docs/recon/), not unknown-unknowns: PP esports league
    # ids need the browser-context fetch; UD sport ids need a live-slate payload.
    "cs2": {"label": "CS2", "enabled": False, "season": ((1, 1), (12, 31)),
            "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None, "mlb_team_names": False,
            "fd": None, "dk_browser": None},
    "lol": {"label": "LoL", "enabled": False, "season": ((1, 1), (12, 31)),
            "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None, "mlb_team_names": False,
            "fd": None, "dk_browser": None},
    "soccer": {"label": "Soccer", "enabled": False, "season": ((1, 1), (12, 31)),
               "pinnacle_league": None, "pp_league_id": None, "ud_sport_id": None, "mlb_team_names": False,
               "fd": None, "dk_browser": None},
```

Note: `fd: None` diverges from the fall-sports rows (dict) because these leagues have no verified FD event type at all; the runner guard is Step 4.

- [ ] **Step 4: Guard the runner against `fd: None`**

In `edge/ev_run_cli.py`, the league loop reads `fd = cfg["fd"]` unconditionally. Wrap the FanDuel pull:

```python
        fd = cfg.get("fd")
        if fd:
            book_rows += _pull_into(src["fanduel"], "fanduel", key, lambda: fanduel_fn(
                event_type=fd["event_type"], tabs=fd["tabs"],
                competition_ids=fd.get("competition_ids"),
                market_style=fd.get("market_style", "player-dash-stat"),
                within_hours=fd.get("within_hours")))
```

(Same guard in `edge/ev_run_local.py` if it duplicates the read — check with `grep -n "cfg\[.fd.\]" edge/ev_run_local.py`; it imports `build_board`, so likely no change.)

- [ ] **Step 5: Add stat aliases**

Append inside `STAT_ALIASES` in `edge/sources.py` (before the closing brace):

```python
    # Esports (PP "MAPS 1-2 <Stat>" display style; UD payload keys like
    # kills_on_maps_1_2 surface as "Kills on Maps 1-2" display names; recon
    # (docs/recon/) verifies raw labels per app before any league enables).
    "maps 1-2 kills": "Kills (Maps 1-2)", "kills on maps 1-2": "Kills (Maps 1-2)",
    "maps 1-2 headshots": "Headshots (Maps 1-2)", "headshots on maps 1-2": "Headshots (Maps 1-2)",
    "maps 1-2 assists": "Assists (Maps 1-2)", "assists on maps 1-2": "Assists (Maps 1-2)",
    "maps 1-2 deaths": "Deaths (Maps 1-2)", "deaths on maps 1-2": "Deaths (Maps 1-2)",
    "maps 1-2 kills + assists": "Kills+Assists (Maps 1-2)", "kills + assists on maps 1-2": "Kills+Assists (Maps 1-2)",
    "maps 1-2 cs": "CS (Maps 1-2)", "cs on maps 1-2": "CS (Maps 1-2)",
    "maps 1-2 fantasy points": "Fantasy Points (Maps 1-2)", "fantasy points on maps 1-2": "Fantasy Points (Maps 1-2)",
    # Soccer (PP/UD/app vocabularies; grading gotcha: passes/tackles are ATTEMPTED
    # on both PP and UD — canon names say so to keep the grader honest).
    "shots": "Shots", "shots o/u": "Shots",
    "shots on target": "Shots On Target", "shots on goal": "Shots On Target", "shots on target o/u": "Shots On Target",
    "passes": "Passes Attempted", "passes attempted": "Passes Attempted", "pass attempts": "Passes Attempted",
    "tackles": "Tackles", "tackles attempted": "Tackles",
    "goals": "Goals", "goals o/u": "Goals",
    "goals + assists": "Goals+Assists", "goals+assists": "Goals+Assists", "goals and assists": "Goals+Assists",
    "shots assisted": "Shots Assisted", "key passes": "Shots Assisted",
    "goalie saves": "Goalkeeper Saves", "goalkeeper saves": "Goalkeeper Saves", "saves": "Goalkeeper Saves",
    "clearances": "Clearances", "crosses": "Crosses", "dribbles attempted": "Dribbles Attempted",
    "fouls": "Fouls", "fouls committed": "Fouls",
```

Collision audit (do not skip): `"assists"` stays mapped to `"Assists"` (WNBA/LoL/soccer share the word; joins are league-scoped in build_board, so no cross-league corruption). `"hits"` (MLB) is untouched. Do NOT alias soccer "assists" separately.

- [ ] **Step 6: Run the suites**

Run: `python -m pytest tests/test_leagues.py tests/test_sources_aliases.py tests/test_ev_run_cli.py tests/test_ev_regression.py -v`
Expected: all PASS (new leagues are disabled → `active_leagues()` unchanged → runner behavior unchanged)

- [ ] **Step 7: Commit**

```bash
git add edge/leagues.py edge/sources.py edge/ev_run_cli.py tests/
git commit -m "feat(leagues): pre-wire cs2/lol/soccer + esports/soccer stat aliases"
```

---

### Task 8: Dashboard anchor-tier badge (separate PR)

**Files:**
- Modify: `dashboard/lib/evBoard.ts` (row type + tier floors)
- Modify: `dashboard/components/MarketEv.tsx` (badge)
- Test: `dashboard/__tests__/evBoard.test.ts` (append)

**Interfaces:**
- Consumes: `anchor_tier?: "anchor_app" | "soft"` on EV rows (absent = sharp), tier floors sharp 0.03 / anchor_app 0.04 / soft 0.05 (mirror of ev.py `TIER_HIGHLIGHT`).
- Produces: rows highlighted only at/above their tier's floor; a small text badge (`APP` / `SOFT`) on non-sharp rows.

- [ ] **Step 1: Read the existing patterns first**

Read `dashboard/lib/evBoard.ts`, `dashboard/components/MarketEv.tsx`, and `dashboard/__tests__/evBoard.test.ts` end-to-end. The repo's design taste is a restrained pro terminal — the badge is muted text (existing muted-badge classes in MarketEv.tsx, e.g. how `line_gap`/`one_sided` rows are already marked; follow that exact pattern), never a colored pill.

- [ ] **Step 2: Append failing tests to `dashboard/__tests__/evBoard.test.ts`** (adapt imports to the file's existing style)

```ts
describe("anchor tiers", () => {
  it("applies the tier's own highlight floor", () => {
    expect(isHighlighted({ market_edge: 0.035 })).toBe(true);                       // sharp floor .03
    expect(isHighlighted({ market_edge: 0.035, anchor_tier: "anchor_app" })).toBe(false); // .04
    expect(isHighlighted({ market_edge: 0.045, anchor_tier: "anchor_app" })).toBe(true);
    expect(isHighlighted({ market_edge: 0.045, anchor_tier: "soft" })).toBe(false); // .05
    expect(isHighlighted({ market_edge: 0.055, anchor_tier: "soft" })).toBe(true);
  });
  it("labels tiers for the badge", () => {
    expect(tierLabel({})).toBe(null);
    expect(tierLabel({ anchor_tier: "anchor_app" })).toBe("APP");
    expect(tierLabel({ anchor_tier: "soft" })).toBe("SOFT");
  });
});
```

If `evBoard.ts` has no `isHighlighted` (the floor may live inline in MarketEv.tsx today against the existing 0.03/0.05 line-gap constants), extract it into `evBoard.ts` as part of this task and re-point the component — the tests define the contract:

```ts
export const TIER_HIGHLIGHT: Record<string, number> = { sharp: 0.03, anchor_app: 0.04, soft: 0.05 };

export function isHighlighted(row: { market_edge?: number | null; anchor_tier?: string; line_gap?: boolean }): boolean {
  if (row.market_edge == null) return false;
  const floor = row.line_gap ? 0.05 : TIER_HIGHLIGHT[row.anchor_tier ?? "sharp"] ?? 0.03;
  return row.market_edge >= floor;
}

export function tierLabel(row: { anchor_tier?: string }): string | null {
  if (row.anchor_tier === "anchor_app") return "APP";
  if (row.anchor_tier === "soft") return "SOFT";
  return null;
}
```

- [ ] **Step 3: Run dashboard tests**

Run: `cd dashboard && npx vitest run __tests__/evBoard.test.ts`
Expected: FAIL first, PASS after implementing; then `npx vitest run` (full suite) PASS.

- [ ] **Step 4: Wire the badge into `MarketEv.tsx`**

Render `tierLabel(row)` next to the existing line-gap/one-sided markers using their exact classes; league filter needs no change if it derives from row `league` values (verify by reading `Filters.tsx` / `filters.ts` — if the league list is hardcoded, add the three new labels there).

- [ ] **Step 5: Commit + PR**

```bash
git checkout -b feat/crossapp-dashboard
git add dashboard/
git commit -m "feat(dashboard): anchor-tier badge + per-tier highlight floors"
```

---

### Task 9: App recon (parallelizable from the start; docs PR)

**Files:**
- Create: `docs/recon/2026-07-12-app-recon.md`
- Create: `tests/fixtures/recon/<app>.json` (captured payload sample per feasible app)
- Create: `edge/recon_sharpness_cli.py`

**Interfaces:**
- Consumes: `edge.anchor.sharpness_report`, `edge.ev.consensus`, existing pinnacle/fanduel fetchers.
- Produces: the go/no-go table Task 10 turns into per-app adapter tasks.

- [ ] **Step 1: Write `edge/recon_sharpness_cli.py`**

```python
"""CLI: sharpness-test captured app prices against a LIVE sharp consensus.

Run:  python -m edge.recon_sharpness_cli tests/fixtures/recon/<app>_rows.json

The input file holds normalized book rows captured during recon:
[{"book": "<app>", "player": ..., "prop_type": ..., "line": ...,
  "over_american": ..., "under_american": ...}, ...] for MLB and/or WNBA props.
Prints the spec's verdict (median gap < 0.015 over >= 50 two-sided overlaps)."""
import json
import sys

from edge.anchor import sharpness_report
from edge.ev import consensus
from edge.data.fanduel import fetch_fd_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.leagues import LEAGUES


def sharp_rows(league_keys=("mlb", "wnba")):
    rows = []
    for key in league_keys:
        cfg = LEAGUES[key]
        if cfg.get("pinnacle_league"):
            rows += fetch_pinnacle_props(cfg["pinnacle_league"])
        fd = cfg.get("fd")
        if fd:
            rows += fetch_fd_props(event_type=fd["event_type"], tabs=fd["tabs"],
                                   competition_ids=fd.get("competition_ids"),
                                   market_style=fd.get("market_style", "player-dash-stat"),
                                   within_hours=fd.get("within_hours"))
    return rows


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        app_rows = json.load(f)
    report = sharpness_report(consensus(app_rows, keep_by_book=True),
                              consensus(sharp_rows()))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
```

Commit it on the foundation branch (`git add edge/recon_sharpness_cli.py && git commit -m "feat(recon): sharpness-test CLI"`).

- [ ] **Step 2: Per-app recon procedure** (one worker per app: rebet, parlayplay, onyxodds, fliff, boom, sleeper, prophetx, hotstreak)

For each app, in order:
1. Web-research its line-delivery mechanism (official API docs, community reverse-engineering, GitHub scrapers). Check for an FD-style public web API before concluding login-gated.
2. Probe candidate endpoints from this machine with `requests` + browser UA. Known starting points: HotStreak has a public GraphQL API (`api.hotstreak.gg`, community-documented); ParlayPlay and Boom expose JSON under their web apps; Sleeper picks ride `api.sleeper.app`; ProphetX has a documented partner API; Fliff/Rebet/OnyxOdds are app-first — check their web clients' XHR.
3. Capture one representative payload per feasible app to `tests/fixtures/recon/<app>.json` (raw), plus — where MLB/WNBA props exist with two-sided prices — a normalized `tests/fixtures/recon/<app>_rows.json` and run the Step-1 CLI for the sharpness verdict.
4. Record per app: `api_type` (public / auth-gated / app-only), `sports` (which of mlb/wnba/tennis/cs2/lol/soccer), `pricing` (per-pick american / multipliers+base / flat), `two_sided` (bool), `live_lines` (bool/unknown), `auth_notes`, `sharpness` (report or n/a), `go_no_go` + one-line reason.

- [ ] **Step 3: Write the report**

`docs/recon/2026-07-12-app-recon.md`: one summary go/no-go table (columns exactly the Step-2 fields), then a per-app section with endpoints, headers, gotchas, and the captured-fixture path. Apps that fail get the leagues.py-style exclusion note (what was tried, why infeasible, what would reopen it).

- [ ] **Step 4: Commit + PR**

```bash
git checkout -b docs/app-recon
git add docs/recon/ tests/fixtures/recon/
git commit -m "docs(recon): 8-app line-delivery recon + sharpness verdicts"
```

---

### Task 10: Author the per-app adapter plan (plan 2)

**Files:**
- Create: `docs/superpowers/plans/<date>-the-edge-app-adapters.md`

**Interfaces:**
- Consumes: the recon report (Task 9) + the adapter contract: emit `sources.normalize_prop(...)` shapes with `platform` = registry key, per-pick odds in the UD `odds` shape; register in `edge/apps.py`; wire fetch in `ev_run_cli`/`ev_run_local` behind `_pull_into`; fixture + parser tests per app (`pp_sample.json` pattern); envelope health lane.
- Produces: one task per GO app (easiest first), each an independently shippable PR, written to the same standard as this plan (full code, TDD steps, exact fixtures). Apps whose sharpness verdict is anchor-grade get `role: "anchor"`; ProphetX is the expected case. Plan 2 must also include the spec's scheduled re-classification task: a periodic sharpness re-run (piggybacking the weekly calibrate-dispersion.yml workflow) so an app that sharpens over time flips from target to anchor instead of silently leaking EV.

- [ ] **Step 1:** Read the recon report; for each GO app draft its task from the captured fixture (parser code against real payload).
- [ ] **Step 2:** Self-review against this plan's Global Constraints; commit the plan doc.

---

## Execution notes

- **Order:** Task 9 (recon) runs in parallel with Tasks 1–8 from the start — different files, different PRs. Tasks 1→3→4→5→6 are strictly sequential (same files); Task 2 can run any time before 5; Task 7 after 6; Task 8 after 5 (needs the row contract).
- **Subagent tiering (user directive):** Sonnet for Tasks 1, 2, 7, 8 and the Task 9 probe workers; Opus for Tasks 3–6 (EV math on the proven path), the Task 9 report synthesis, and Task 10.
- **Out of scope (spec):** Feed 3 live extension, projection models, skill content, golf/UFC, Airtable enum additions (deferred to the per-app enable PRs when an app becomes bettable).
