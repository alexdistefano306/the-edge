# The Edge Dashboard — Phase A: Data Contract + Scan Enrichment (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `edge.scan` emit a single, rich `board.json` (every sourced prop, each annotated with the model's projection, the inputs that fed it, recent-form vs the line, and home/away splits — or a `skip_reason` when un-rated), and publish it to Vercel Blob.

**Architecture:** New pure analytics functions on the game log (`recent_form`, `splits_summary` in `edge/data/mlb.py`), a new board-assembly module (`edge/board.py`) that mirrors the existing injected-callable pattern from `edge/pipeline.py`, scan wiring that fetches each player's log once and builds the board, and a thin `edge/publish.py` Blob uploader. `focus_set.json` is derived from the board for back-compat with the v3.0 skill.

**Tech Stack:** Pure-Python (stdlib only, no numpy/scipy), pytest, MLB StatsAPI (already wired), Vercel Blob REST API (`requests`).

---

## File Structure

- `edge/data/mlb.py` *(modify)* — add `recent_form()` and `splits_summary()` next to the existing `aggregate_*` gamelog functions. They read the same split lists, so they live with the other gamelog parsers.
- `edge/board.py` *(create)* — board assembly: `PROP_STAT_KEY`, `slug()`, `build_board_entry()`, `build_board()`, `board_envelope()`. One responsibility: turn props + enrichment into the `board.json` data structure. Pure (timestamps injected).
- `edge/scan.py` *(modify)* — build the real `enrich(prop)` closure (fetch log once, aggregate, project, enrich), call `build_board`, write `board.json`, derive `focus_set.json`, add `--publish`.
- `edge/publish.py` *(create)* — `blob_put()` (build + send the Vercel Blob PUT) and `publish_board()`. Request construction is unit-tested; the live upload is smoke-tested manually.
- `tests/data/test_mlb.py` *(modify)* — tests for `recent_form` / `splits_summary`.
- `tests/test_board.py` *(create)* — tests for board assembly.
- `tests/test_publish.py` *(create)* — tests for Blob request construction.
- `tests/fixtures/sample_board.json` *(create)* — a committed contract sample the Phase B dashboard builds against offline.

---

### Task 1: `recent_form()` — per-game series vs the line

**Files:**
- Modify: `edge/data/mlb.py` (add after `aggregate_hitter_gamelog`)
- Test: `tests/data/test_mlb.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/data/test_mlb.py`:

```python
from edge.data.mlb import recent_form, splits_summary

# newest-first gamelog splits with date/opponent/isHome, like fetch_*_gamelog returns
FORM_SPLITS = [
    {"date": "2026-06-20", "isHome": True,  "opponent": {"name": "Boston Red Sox"}, "stat": {"hits": 3, "totalBases": 4, "strikeOuts": 1, "plateAppearances": 5}},
    {"date": "2026-06-19", "isHome": True,  "opponent": {"name": "Boston Red Sox"}, "stat": {"hits": 2, "totalBases": 2, "strikeOuts": 0, "plateAppearances": 4}},
    {"date": "2026-06-18", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 0, "totalBases": 0, "strikeOuts": 2, "plateAppearances": 4}},
    {"date": "2026-06-17", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 1, "totalBases": 1, "strikeOuts": 1, "plateAppearances": 3}},
    {"date": "2026-06-16", "isHome": False, "opponent": {"name": "Tampa Bay Rays"}, "stat": {"hits": 2, "totalBases": 5, "strikeOuts": 0, "plateAppearances": 4}},
    {"date": "2026-06-15", "isHome": True,  "opponent": {"name": "Toronto Blue Jays"}, "stat": {"hits": 1, "totalBases": 1, "strikeOuts": 1, "plateAppearances": 4}},
]


def test_recent_form_games_and_over_rate():
    rf = recent_form(FORM_SPLITS, "hits", line=1.5, last_n=5)
    assert rf["sample"] == 5
    assert len(rf["games"]) == 5
    # newest first; values 3,2,0,1,2 vs 1.5 -> over,over,under,under,over
    assert [g["value"] for g in rf["games"]] == [3, 2, 0, 1, 2]
    assert [g["over"] for g in rf["games"]] == [True, True, False, False, True]
    assert rf["over_count"] == 3
    assert abs(rf["over_rate_vs_current_line"] - 0.6) < 1e-9


def test_recent_form_labels_home_and_away():
    rf = recent_form(FORM_SPLITS, "hits", line=1.5, last_n=3)
    assert rf["games"][0]["opp"] == "Boston Red Sox"      # isHome True -> no @
    assert rf["games"][2]["opp"] == "@Tampa Bay Rays"     # away -> @


def test_recent_form_empty_is_safe():
    rf = recent_form([], "hits", line=1.5)
    assert rf["sample"] == 0
    assert rf["over_rate_vs_current_line"] is None
    assert rf["games"] == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/data/test_mlb.py -k recent_form -v`
Expected: FAIL — `ImportError: cannot import name 'recent_form'`.

- [ ] **Step 3: Implement `recent_form`**

Add to `edge/data/mlb.py`:

```python
def recent_form(splits, stat_key, line, last_n=15):
    """Per-game series (newest first) of `stat_key` vs `line`, with over-rate.
    `splits` are gamelog splits as returned by fetch_*_gamelog (newest first).
    Tolerates missing date/opponent/isHome fields."""
    window = splits[:last_n]
    games = []
    for s in window:
        v = s.get("stat", {}).get(stat_key, 0)
        opp = (s.get("opponent") or {}).get("name") or ""
        if opp and not s.get("isHome", True):
            opp = "@" + opp
        games.append({"date": s.get("date"), "opp": opp, "value": v, "over": v > line})
    over_count = sum(1 for g in games if g["over"])
    vals = [g["value"] for g in games]
    l5 = vals[:5]
    return {
        "stat_key": stat_key,
        "games": games,
        "sample": len(games),
        "over_count": over_count,
        "over_rate_vs_current_line": round(over_count / len(games), 4) if games else None,
        "l5_avg": round(sum(l5) / len(l5), 3) if l5 else 0.0,
        "l15_avg": round(sum(vals) / len(vals), 3) if vals else 0.0,
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/data/test_mlb.py -k recent_form -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(board): recent_form — per-game series vs the line with over-rate"
```

---

### Task 2: `splits_summary()` — home/away per-game averages

**Files:**
- Modify: `edge/data/mlb.py` (add after `recent_form`)
- Test: `tests/data/test_mlb.py` (reuses `FORM_SPLITS`)

- [ ] **Step 1: Write the failing tests**

Add to `tests/data/test_mlb.py`:

```python
def test_splits_summary_home_away_averages():
    sp = splits_summary(FORM_SPLITS, "hits")
    # home games: 2026-06-20 (3), 06-19 (2), 06-15 (1) -> avg 2.0 over 3
    assert sp["home"]["games"] == 3
    assert abs(sp["home"]["avg"] - 2.0) < 1e-9
    # away games: 06-18 (0), 06-17 (1), 06-16 (2) -> avg 1.0 over 3
    assert sp["away"]["games"] == 3
    assert abs(sp["away"]["avg"] - 1.0) < 1e-9


def test_splits_summary_empty_is_safe():
    sp = splits_summary([], "hits")
    assert sp["home"] == {"games": 0, "avg": 0.0}
    assert sp["away"] == {"games": 0, "avg": 0.0}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/data/test_mlb.py -k splits_summary -v`
Expected: FAIL — `ImportError: cannot import name 'splits_summary'`.

- [ ] **Step 3: Implement `splits_summary`**

Add to `edge/data/mlb.py`:

```python
def splits_summary(splits, stat_key):
    """Home vs away per-game average of `stat_key`. Defaults missing isHome to home."""
    home = [s.get("stat", {}).get(stat_key, 0) for s in splits if s.get("isHome", True)]
    away = [s.get("stat", {}).get(stat_key, 0) for s in splits if not s.get("isHome", True)]
    def summ(vals):
        return {"games": len(vals), "avg": round(sum(vals) / len(vals), 3) if vals else 0.0}
    return {"home": summ(home), "away": summ(away)}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/data/test_mlb.py -k splits_summary -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(board): splits_summary — home/away per-game averages"
```

---

### Task 3: `edge/board.py` — `slug()` + `build_board_entry()`

**Files:**
- Create: `edge/board.py`
- Test: `tests/test_board.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_board.py`:

```python
from edge.board import slug, build_board_entry

PROP = {
    "player": "Aaron Judge", "player_id": 592450, "team": "New York Yankees",
    "opponent": "Boston Red Sox", "venue": "Fenway Park",
    "prop_type": "Hits", "line": 1.5, "platform": "Underdog",
}

ENRICHED = {
    "projection": {"mu": 1.84, "prob_over": 0.82, "variance_class": "stable"},
    "inputs": {"model": "hitter_per_pa", "per_pa_rate": 0.31, "expected_pa": 4.3,
               "park_factor": 1.0, "games_sampled": 14, "season": 2026},
    "recent_form": {"stat_key": "hits", "games": [], "sample": 0,
                    "over_count": 0, "over_rate_vs_current_line": None,
                    "l5_avg": 0.0, "l15_avg": 0.0},
    "splits": {"home": {"games": 0, "avg": 0.0}, "away": {"games": 0, "avg": 0.0}},
    "context": {"venue": "Fenway Park", "park_factor": 1.0},
    "data_gaps": [],
}


def test_slug_is_stable_and_kebab():
    assert slug(PROP) == "aaron-judge-hits-1.5-underdog"


def test_entry_projectable_carries_rating_and_inputs():
    e = build_board_entry(PROP, ENRICHED, rank=1, in_focus=True, prerank=0.32)
    assert e["id"] == "aaron-judge-hits-1.5-underdog"
    assert e["projectable"] is True
    assert e["in_focus"] is True
    assert e["rank"] == 1
    assert e["prerank_score"] == 0.32
    assert e["projection"]["lean"] == "OVER"   # prob_over 0.82 -> OVER
    assert e["inputs"]["model"] == "hitter_per_pa"
    assert e["line"] == 1.5
    assert e["book"] == "Underdog"
    # reserved slots present but empty until later phases
    assert e["opponent_context"] is None
    assert e["line_history"] == []


def test_entry_lean_thresholds():
    over = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.62, "variance_class": "stable"}})
    under = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.30, "variance_class": "stable"}})
    flat = build_board_entry(PROP, {**ENRICHED, "projection": {"mu": 9, "prob_over": 0.52, "variance_class": "stable"}})
    assert over["projection"]["lean"] == "OVER"
    assert under["projection"]["lean"] == "UNDER"
    assert flat["projection"]["lean"] == "lean"


def test_entry_skip_reason_when_not_projectable():
    e = build_board_entry(PROP, {"skip_reason": "player_id_unresolved"})
    assert e["projectable"] is False
    assert e["projection"] is None
    assert e["inputs"] is None
    assert e["skip_reason"] == "player_id_unresolved"
    assert e["id"] == "aaron-judge-hits-1.5-underdog"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_board.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.board'`.

- [ ] **Step 3: Implement `slug` + `build_board_entry`**

Create `edge/board.py`:

```python
"""Board assembly: turn sourced props + per-prop enrichment into the board.json
data structure. Pure — timestamps and source counts are injected by the caller.

`enrich(prop)` (supplied by the scan, stubbed in tests) returns either:
  {projection, inputs, recent_form, splits, context, data_gaps}   # projectable
  {skip_reason: "..."}                                            # not projectable
"""
import re

from edge.prerank import prerank_score

# prop_type -> the per-game gamelog stat key it maps to
PROP_STAT_KEY = {"Strikeouts": "strikeOuts", "Hits": "hits", "Total Bases": "totalBases"}


def _kebab(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def slug(prop):
    """Stable id for a prop: player-proptype-line-platform."""
    return "-".join((_kebab(prop["player"]), _kebab(prop["prop_type"]),
                     str(prop["line"]), _kebab(prop.get("platform"))))


def _lean(prob_over):
    if prob_over >= 0.55:
        return "OVER"
    if prob_over <= 0.45:
        return "UNDER"
    return "lean"


def build_board_entry(prop, enriched, rank=None, in_focus=False, prerank=None):
    """One board.json prop entry. Projectable entries carry the rating + inputs;
    others carry only a skip_reason. Reserves slots for later-phase data."""
    base = {
        "id": slug(prop),
        "player": prop["player"],
        "player_id": prop.get("player_id"),
        "team": prop.get("team"),
        "opponent": prop.get("opponent"),
        "venue": prop.get("venue"),
        "prop_type": prop["prop_type"],
        "line": prop["line"],
        "book": prop.get("platform"),
    }
    if "projection" not in enriched:
        base.update({
            "projectable": False, "in_focus": False, "rank": None, "prerank_score": None,
            "projection": None, "inputs": None, "recent_form": None, "splits": None,
            "opponent_context": None, "conditions": None, "line_history": [],
            "data_gaps": [], "skip_reason": enriched.get("skip_reason", "not_projectable"),
        })
        return base
    proj = dict(enriched["projection"])
    proj["lean"] = _lean(proj["prob_over"])
    base.update({
        "projectable": True, "in_focus": in_focus, "rank": rank, "prerank_score": prerank,
        "projection": proj,
        "inputs": enriched["inputs"],
        "recent_form": enriched.get("recent_form"),
        "splits": enriched.get("splits"),
        "opponent_context": enriched.get("opponent_context"),   # None until Phase D
        "conditions": enriched.get("conditions"),               # None until Phase D
        "line_history": enriched.get("line_history", []),       # grows from archive
        "data_gaps": enriched.get("data_gaps", []),
        "skip_reason": None,
    })
    return base
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_board.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add edge/board.py tests/test_board.py
git commit -m "feat(board): slug + build_board_entry with lean + reserved slots"
```

---

### Task 4: `build_board()` — rank projectable, flag focus, keep everything

**Files:**
- Modify: `edge/board.py`
- Test: `tests/test_board.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_board.py`:

```python
from edge.board import build_board

BOARD_PROPS = [
    {"player": "A", "prop_type": "Strikeouts", "line": 6.5, "platform": "PP"},
    {"player": "B", "prop_type": "Hits", "line": 1.5, "platform": "UD"},
    {"player": "Z", "prop_type": "Hits", "line": 0.5, "platform": "UD"},  # not projectable
]

_E = {"inputs": {}, "recent_form": {}, "splits": {}, "context": {}, "data_gaps": []}
ENRICH_MAP = {
    "A": {**_E, "projection": {"mu": 8.0, "prob_over": 0.80, "variance_class": "stable"}},
    "B": {**_E, "projection": {"mu": 1.1, "prob_over": 0.58, "variance_class": "medium"}},
    "Z": {"skip_reason": "player_id_unresolved"},
}


def test_build_board_ranks_focus_and_keeps_unprojectable():
    entries = build_board(BOARD_PROPS, lambda p: ENRICH_MAP[p["player"]], top_n=1)
    by_player = {e["player"]: e for e in entries}
    # all three props are present (full board, nothing dropped)
    assert set(by_player) == {"A", "B", "Z"}
    # A has the bigger stable edge -> rank 1, in focus; B rank 2, not in focus (top_n=1)
    assert by_player["A"]["rank"] == 1 and by_player["A"]["in_focus"] is True
    assert by_player["B"]["rank"] == 2 and by_player["B"]["in_focus"] is False
    # Z kept but unprojectable, no rank
    assert by_player["Z"]["projectable"] is False and by_player["Z"]["rank"] is None
    # ranked entries come before unprojectable ones
    assert [e["player"] for e in entries] == ["A", "B", "Z"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_board.py -k build_board -v`
Expected: FAIL — `ImportError: cannot import name 'build_board'`.

- [ ] **Step 3: Implement `build_board`**

Add to `edge/board.py`:

```python
def build_board(props, enrich, top_n=15):
    """Build all board entries. Every prop is kept. Projectable props are ranked
    by pre-rank score (rank 1..k); the top `top_n` get in_focus=True. Returns the
    ranked projectable entries first, then the unprojectable ones in input order."""
    scored, skipped = [], []
    for prop in props:
        e = enrich(prop)
        if "projection" not in e:
            skipped.append(build_board_entry(prop, e))
            continue
        score = prerank_score(e["projection"]["prob_over"], e["projection"]["variance_class"])
        scored.append((score, prop, e))
    scored.sort(key=lambda t: t[0], reverse=True)
    ranked = [build_board_entry(prop, e, rank=i, in_focus=(i <= top_n), prerank=round(score, 4))
              for i, (score, prop, e) in enumerate(scored, start=1)]
    return ranked + skipped
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_board.py -v`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add edge/board.py tests/test_board.py
git commit -m "feat(board): build_board ranks focus, keeps full board"
```

---

### Task 5: `board_envelope()` — top-level document

**Files:**
- Modify: `edge/board.py`
- Test: `tests/test_board.py`

- [ ] **Step 1: Write the failing test**

Add to `tests/test_board.py`:

```python
from edge.board import board_envelope


def test_board_envelope_wraps_entries_with_metadata():
    entries = [{"id": "x"}]
    env = board_envelope(entries, source_counts={"prizepicks": 5, "underdog": 7, "merged_deduped": 12},
                          season=2026, generated_at="2026-06-22T23:25:00Z")
    assert env["schema_version"] == 2
    assert env["generated_at"] == "2026-06-22T23:25:00Z"
    assert env["season"] == 2026
    assert env["source_counts"]["merged_deduped"] == 12
    assert env["props"] == entries
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_board.py -k envelope -v`
Expected: FAIL — `ImportError: cannot import name 'board_envelope'`.

- [ ] **Step 3: Implement `board_envelope`**

Add to `edge/board.py`:

```python
def board_envelope(entries, source_counts, season, generated_at, slate=None):
    """Top-level board.json document. `generated_at` is injected (ISO-8601 string)
    so this stays pure and testable."""
    return {
        "schema_version": 2,
        "generated_at": generated_at,
        "season": season,
        "slate": slate or {},
        "source_counts": source_counts,
        "props": entries,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_board.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add edge/board.py tests/test_board.py
git commit -m "feat(board): board_envelope top-level document"
```

---

### Task 6: Wire `scan.py` — emit `board.json`, derive `focus_set.json`

**Files:**
- Modify: `edge/scan.py`
- Verification: manual smoke (live network); full offline suite must stay green.

- [ ] **Step 1: Replace `make_projector`/`context_for`/`main` with a board-building scan**

Replace lines 46–107 of `edge/scan.py` (from `def make_projector` through the end) with:

```python
def make_enricher(season=SEASON):
    """Return enrich(prop): fetch the player's log once, project, and enrich.
    Returns the projectable dict or {'skip_reason': ...}. Caches player-id lookups."""
    id_cache = {}

    def enrich(prop):
        prop_type = prop["prop_type"]
        if prop_type not in PROJECTABLE:
            return {"skip_reason": "not_projectable"}
        stat_key = PROP_STAT_KEY[prop_type]
        cache_key = (prop["player"], prop.get("team"))
        if cache_key not in id_cache:
            try:
                id_cache[cache_key] = fetch_player_id(prop["player"], team=prop.get("team"))
            except Exception:
                id_cache[cache_key] = None
        pid = id_cache[cache_key]
        if not pid:
            return {"skip_reason": "player_id_unresolved"}
        try:
            role = classify_prop(prop_type)
            if role == "pitcher":
                data = fetch_pitcher_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_pitcher_gamelog(data)
                if not agg.get("k_pct"):
                    return {"skip_reason": "insufficient_history"}
                stats = {"k_pct": agg["k_pct"], "expected_ip": agg.get("avg_ip") or DEFAULT_EXPECTED_IP}
                inputs = {"model": "pitcher_k", "season": season, "k_pct": round(agg["k_pct"], 4),
                          "expected_ip": round(stats["expected_ip"], 2), "games_sampled": agg["games"]}
            else:
                data = fetch_hitter_gamelog(pid, season)
                splits = (data.get("stats") or [{}])[0].get("splits", [])
                agg = aggregate_hitter_gamelog(data)
                rate = agg["hits_per_pa"] if prop_type == "Hits" else agg["tb_per_pa"]
                if not rate:
                    return {"skip_reason": "insufficient_history"}
                park = park_factor(prop.get("venue"))
                stats = {"per_pa_rate": rate, "park_factor": park}
                inputs = {"model": "hitter_per_pa", "season": season, "per_pa_rate": round(rate, 4),
                          "expected_pa": 4.3, "park_factor": park, "games_sampled": agg["games"]}
            projection = project_prop(prop, stats)
            if projection is None:
                return {"skip_reason": "no_projector"}
            return {
                "projection": projection,
                "inputs": inputs,
                "recent_form": recent_form(splits, stat_key, prop["line"]),
                "splits": splits_summary(splits, stat_key),
                "context": {"venue": prop.get("venue"), "park_factor": park_factor(prop.get("venue"))},
                "data_gaps": [] if prop.get("opponent") else ["opponent"],
            }
        except Exception as e:
            print(f"  enrich failed for {prop['player']} {prop_type}: {type(e).__name__}")
            return {"skip_reason": "insufficient_history"}

    return enrich


def main(top_n=15, publish=False):
    boards = collect_props()
    props = dedupe_props(boards)
    print(f"merged + deduped: {len(props)} props")

    entries = build_board(props, make_enricher(), top_n=top_n)
    counts = {"merged_deduped": len(props),
              "projectable": sum(1 for e in entries if e["projectable"]),
              "in_focus": sum(1 for e in entries if e["in_focus"])}
    env = board_envelope(entries, source_counts=counts, season=SEASON,
                         generated_at=datetime.now(timezone.utc).isoformat())

    board_path = os.path.join(HERE, "..", "board.json")
    with open(board_path, "w", encoding="utf-8") as fh:
        json.dump(env, fh, indent=2, default=str)

    # back-compat: derive focus_set.json (reasoning_view/meta, line withheld) from focus entries
    focus = [_to_reasoning_packet(e) for e in entries if e["in_focus"]]
    focus_path = os.path.join(HERE, "..", "focus_set.json")
    with open(focus_path, "w", encoding="utf-8") as fh:
        json.dump(focus, fh, indent=2, default=str)

    print(f"\nboard: {len(entries)} props ({counts['projectable']} rated, {counts['in_focus']} in focus) -> board.json")
    for e in entries:
        if e["in_focus"]:
            p = e["projection"]
            print(f"  {e['player']:24s} {e['prop_type']:14s} P(over)={p['prob_over']:.2f} {p['lean']}")

    if publish:
        from edge.publish import publish_board
        url = publish_board(env)
        print(f"published -> {url}")
    else:
        print("\nNext: open the dashboard, or run with --publish to upload board.json.")


def _to_reasoning_packet(entry):
    """A focus entry -> the v3.0 skill's reasoning_view/meta shape (line withheld)."""
    return {
        "reasoning_view": {
            "player": entry["player"], "team": entry["team"], "opponent": entry["opponent"],
            "prop_type": entry["prop_type"], "projection": entry["projection"],
            "recent_form": entry["recent_form"], "splits": entry["splits"],
            "inputs": entry["inputs"], "data_gaps": entry["data_gaps"],
        },
        "meta": {"line": entry["line"], "platform": entry["book"], "player_id": entry["player_id"]},
    }


if __name__ == "__main__":
    import sys
    main(publish="--publish" in sys.argv)
```

- [ ] **Step 2: Update the imports block at the top of `edge/scan.py`**

Replace the existing import lines (11–22) with:

```python
import json
import os
import sys
from datetime import datetime, timezone

from edge.data import prizepicks, underdog
from edge.data.mlb import (
    fetch_player_id, fetch_pitcher_gamelog, fetch_hitter_gamelog,
    aggregate_pitcher_gamelog, aggregate_hitter_gamelog,
    recent_form, splits_summary,
)
from edge.data.parks import park_factor
from edge.sources import merge_boards, dedupe_props
from edge.live import classify_prop, project_prop
from edge.board import build_board, board_envelope, PROP_STAT_KEY
```

- [ ] **Step 3: Run the full offline suite (must stay green)**

Run: `python -m pytest -q`
Expected: PASS — the prior 78 tests plus the new board/mlb tests. (`tests/test_pipeline.py` still tests `assemble_focus_set`, which is untouched and still imported by nothing in scan — leave it.)

- [ ] **Step 4: Manual live smoke (on your machine, network up)**

Run: `python -m edge.scan`
Expected: prints source counts, "board: N props (M rated, K in focus) -> board.json", and a focus list. Confirm `board.json` exists and a rated entry has non-empty `recent_form.games` and a `projection.lean`. Confirm `focus_set.json` still has `reasoning_view`/`meta` with no `line` inside `reasoning_view`.

- [ ] **Step 5: Commit**

```bash
git add edge/scan.py
git commit -m "feat(scan): emit rich board.json, derive focus_set.json from it"
```

---

### Task 7: `edge/publish.py` — upload `board.json` to Vercel Blob

**Files:**
- Create: `edge/publish.py`
- Test: `tests/test_publish.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_publish.py`:

```python
from edge import publish


def test_blob_put_builds_authorized_request(monkeypatch):
    captured = {}

    class FakeResp:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"url": "https://blob.vercel-storage.com/board.json"}

    def fake_put(url, data=None, headers=None, timeout=None):
        captured.update(url=url, data=data, headers=headers)
        return FakeResp()

    monkeypatch.setattr(publish.requests, "put", fake_put)
    out = publish.blob_put("board.json", b"{}", token="vbl_TEST")
    assert out == "https://blob.vercel-storage.com/board.json"
    assert "board.json" in captured["url"]
    assert captured["headers"]["authorization"] == "Bearer vbl_TEST"
    assert captured["headers"]["x-content-type"] == "application/json"
    assert captured["data"] == b"{}"


def test_publish_board_reads_token_from_env(monkeypatch):
    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vbl_ENV")
    seen = {}
    monkeypatch.setattr(publish, "blob_put",
                        lambda path, data, token: seen.update(path=path, token=token) or "ok")
    out = publish.publish_board({"schema_version": 2})
    assert out == "ok"
    assert seen["token"] == "vbl_ENV"
    assert seen["path"] == "board.json"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_publish.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.publish'`.

- [ ] **Step 3: Implement `edge/publish.py`**

Create `edge/publish.py`:

```python
"""Publish board.json to Vercel Blob (overwriting a stable path) so the dashboard
can read it. Fails loudly — a failed upload raises, it does not silently no-op."""
import json
import os

import requests

BLOB_API = "https://blob.vercel-storage.com"
TIMEOUT = 30


def blob_put(path, data, token):
    """PUT bytes to Vercel Blob at `path`, overwriting. Returns the public URL."""
    headers = {
        "authorization": f"Bearer {token}",
        "x-content-type": "application/json",
        "x-add-random-suffix": "0",          # stable path, overwrite each scan
    }
    r = requests.put(f"{BLOB_API}/{path}", data=data, headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()["url"]


def publish_board(env, path="board.json"):
    """Upload a board envelope dict as JSON. Token from BLOB_READ_WRITE_TOKEN."""
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    data = json.dumps(env, default=str).encode("utf-8")
    return blob_put(path, data, token)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_publish.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Manual live verification (when a Blob store + token exist)**

In the Vercel dashboard create a Blob store; copy its `BLOB_READ_WRITE_TOKEN`. Then:
`BLOB_READ_WRITE_TOKEN=vbl_... python -m edge.scan --publish`
Expected: ends with `published -> https://...blob.vercel-storage.com/board.json`; opening that URL returns the JSON.

- [ ] **Step 6: Commit**

```bash
git add edge/publish.py tests/test_publish.py
git commit -m "feat(publish): upload board.json to Vercel Blob (loud failure)"
```

---

### Task 8: Commit a contract fixture + update the runbook

**Files:**
- Create: `tests/fixtures/sample_board.json`
- Modify: `README.md`

- [ ] **Step 1: Create the contract sample the dashboard builds against**

Create `tests/fixtures/sample_board.json` (hand-authored, matches the §4 contract; the Phase B dashboard imports this as a fixture before live data exists):

```json
{
  "schema_version": 2,
  "generated_at": "2026-06-22T23:25:00Z",
  "season": 2026,
  "slate": { "games": 12 },
  "source_counts": { "merged_deduped": 1478, "projectable": 240, "in_focus": 15 },
  "props": [
    {
      "id": "hunter-brown-strikeouts-5.5-underdog",
      "player": "Hunter Brown", "player_id": 686613, "team": "Houston Astros",
      "opponent": "Toronto Blue Jays", "venue": "Daikin Park",
      "prop_type": "Strikeouts", "line": 5.5, "book": "Underdog",
      "projectable": true, "in_focus": true, "rank": 1, "prerank_score": 0.385,
      "projection": { "mu": 9.01, "prob_over": 0.88, "variance_class": "stable", "lean": "OVER" },
      "inputs": { "model": "pitcher_k", "season": 2026, "k_pct": 0.301, "expected_ip": 6.0, "games_sampled": 14 },
      "recent_form": { "stat_key": "strikeOuts",
        "games": [ { "date": "2026-06-17", "opp": "@SEA", "value": 8, "over": true },
                   { "date": "2026-06-12", "opp": "OAK", "value": 6, "over": true },
                   { "date": "2026-06-07", "opp": "@LAA", "value": 4, "over": false } ],
        "sample": 3, "over_count": 2, "over_rate_vs_current_line": 0.667, "l5_avg": 6.0, "l15_avg": 6.0 },
      "splits": { "home": { "games": 7, "avg": 6.4 }, "away": { "games": 7, "avg": 5.9 } },
      "opponent_context": null, "conditions": null, "line_history": [],
      "data_gaps": [], "skip_reason": null
    },
    {
      "id": "tyler-phillips-strikeouts-4.5-underdog",
      "player": "Tyler Phillips", "player_id": 663554, "team": "Miami Marlins",
      "opponent": "Texas Rangers", "venue": "loanDepot park",
      "prop_type": "Strikeouts", "line": 4.5, "book": "Underdog",
      "projectable": true, "in_focus": true, "rank": 2, "prerank_score": 0.34,
      "projection": { "mu": 2.28, "prob_over": 0.08, "variance_class": "stable", "lean": "UNDER" },
      "inputs": { "model": "pitcher_k", "season": 2026, "k_pct": 0.142, "expected_ip": 4.8, "games_sampled": 9 },
      "recent_form": { "stat_key": "strikeOuts",
        "games": [ { "date": "2026-06-16", "opp": "ATL", "value": 2, "over": false },
                   { "date": "2026-06-10", "opp": "@WSH", "value": 3, "over": false } ],
        "sample": 2, "over_count": 0, "over_rate_vs_current_line": 0.0, "l5_avg": 2.5, "l15_avg": 2.5 },
      "splits": { "home": { "games": 5, "avg": 2.6 }, "away": { "games": 4, "avg": 2.0 } },
      "opponent_context": null, "conditions": null, "line_history": [],
      "data_gaps": [], "skip_reason": null
    },
    {
      "id": "some-hitter-home-runs-0.5-prizepicks",
      "player": "Some Hitter", "player_id": null, "team": "Chicago Cubs",
      "opponent": "St. Louis Cardinals", "venue": "Wrigley Field",
      "prop_type": "Home Runs", "line": 0.5, "book": "PrizePicks",
      "projectable": false, "in_focus": false, "rank": null, "prerank_score": null,
      "projection": null, "inputs": null, "recent_form": null, "splits": null,
      "opponent_context": null, "conditions": null, "line_history": [],
      "data_gaps": [], "skip_reason": "no_projector"
    }
  ]
}
```

- [ ] **Step 2: Validate the fixture parses and matches the entry shape**

Run: `python -c "import json,sys; d=json.load(open('tests/fixtures/sample_board.json')); e=d['props'][0]; assert e['projection']['lean']=='OVER'; assert e['recent_form']['over_rate_vs_current_line']==0.667; print('fixture OK', len(d['props']),'props')"`
Expected: `fixture OK 3 props`.

- [ ] **Step 3: Update the runbook**

In `README.md`, under the daily-run section, add:

```markdown
### Board output (for the dashboard)
`python -m edge.scan` now writes **`board.json`** — the full deduped board, each prop
annotated with the model's projection, the inputs that fed it, recent-form-vs-line, and
home/away splits (or a `skip_reason` when un-rated). It still writes `focus_set.json`
(the in-focus subset, line withheld) for the v3.0 skill.

Add `--publish` to upload `board.json` to Vercel Blob (needs `BLOB_READ_WRITE_TOKEN`):
`python -m edge.scan --publish`
```

- [ ] **Step 4: Run the full suite one more time**

Run: `python -m pytest -q`
Expected: PASS (all).

- [ ] **Step 5: Commit**

```bash
git add tests/fixtures/sample_board.json README.md
git commit -m "docs(board): contract fixture + runbook for board.json"
```

---

## Self-Review

**Spec coverage (Phase A scope only):**
- §4 data contract → Tasks 3–5 (entry, board, envelope) + Task 8 fixture. ✅
- §5.1 game-log richness (recent form) → Task 1. ✅
- §5.2 splits → Task 2. ✅
- §5.3 performance-vs-line → Task 1 (`over_rate_vs_current_line`, per-game `over`). ✅
- §5.5 line kept as reference, no market data → entries carry `line` + `line_history` slot only; no odds fields. ✅
- "keep un-projectable props with skip_reason" → Task 3/4. ✅
- "capture projection inputs" → Task 6 `inputs`. ✅
- "emit board.json, keep focus_set.json" → Task 6. ✅
- "manual --publish to Blob" → Task 7. ✅
- Phase D slots (opponent_context, conditions) → reserved as `null` in Task 3, populated in the Phase D plan. ✅ (out of scope here, intentionally)

**Placeholders:** none — every step has runnable code or an exact command.

**Type/name consistency:** `recent_form(splits, stat_key, line, last_n)`, `splits_summary(splits, stat_key)`, `build_board_entry(prop, enriched, rank, in_focus, prerank)`, `build_board(props, enrich, top_n)`, `board_envelope(entries, source_counts, season, generated_at, slate)`, `PROP_STAT_KEY`, `slug(prop)`, `blob_put(path, data, token)`, `publish_board(env, path)` — used consistently across tasks and the scan wiring. The enrich-dict keys (`projection`/`inputs`/`recent_form`/`splits`/`context`/`data_gaps`/`skip_reason`) match between Task 6's producer and Tasks 3–4's consumer.

**Note on `assemble_focus_set`:** left intact (still unit-tested) but no longer called by `scan` — Phase B/cleanup may retire it once `board.json` fully supersedes the old packet path. Not removed here to keep this plan additive and low-risk.
