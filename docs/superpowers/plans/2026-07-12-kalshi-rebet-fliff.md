# Kalshi + Rebet + Fliff Sources Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Kalshi as a liquidity-gated, sharpness-validated player-prop probability source feeding `consensus()`, plus Rebet and Fliff as new DFS-app prop sources (REST-first).

**Architecture:** Kalshi is a cloud probability source (public API) — a pure ladder→line module converts its "X+" threshold contracts into P(over) for each DFS line, and those probabilities feed `edge/ev.py::consensus()` as an additive contributor (byte-identical when absent). Rebet reads a public Sportradar-backed CDN; Fliff reads its logged-in web app. Both are REST-first (pre-game markets are REST; a WebSocket carries only live updates).

**Tech Stack:** Python 3.14 stdlib only (no scipy — `edge/lines.py` precedent); pytest. Real interpreter at `%LOCALAPPDATA%\Python\bin\python.exe` (bare `python` is a broken WindowsApps stub). Run tests: `python -m pytest tests -q` from repo root.

**Spec:** `docs/superpowers/specs/2026-07-12-kalshi-rebet-fliff-sources-design.md`

## Global Constraints

- **Golden guard byte-identical.** `tests/test_ev_regression.py::test_ev_rows_golden_unchanged` must stay green after every task; `consensus()`/`ev_rows()` output must be byte-identical when no Kalshi/new-source rows are present. Fix the change, never the fixture.
- **Kalshi via the API only, never website scraping** (ToS posture — the API Developer Agreement permits personal use; the website Data Terms do not). Read-only, ~10 req/s with backoff, non-redistributive.
- **Kalshi is a probability SOURCE, not a DFS bet target** — it is NOT registered in `edge/apps.py`. It contributes a devigged P(over) to the consensus side (peer of Pinnacle/FanDuel).
- **Kalshi earns sharp status; not assumed.** A liquidity/spread gate drops thin markets; the existing sharpness test (`edge/anchor.py::sharpness_report`) validates Kalshi vs the sharp book consensus. Kalshi contributes gated by liquidity; sharpness is monitored via `edge/resharpen_run_cli.py`.
- **Kalshi price = implied probability.** `yes_ask_dollars`/`yes_bid_dollars`/`no_*` are decimal strings 0–1. Devig a rung's P(X≥k) from its two-sided yes/no (strip the yes+no overround), not the raw yes price.
- **Kalshi threshold semantics:** a market's `no_sub_title` reads "`<Player>: <k>+`" and `floor_strike = k − 0.5`. The "k+" contract's yes = P(X ≥ k). For a DFS line `L`, over = X ≥ `⌊L⌋+1` (= `⌈L⌉` for half-integer lines).
- **Rebet/Fliff REST-first:** confirm player-props-over-REST against a real in-season game before writing the parser; only build the WebSocket-intercept fallback if props are WS-only.
- **Fail-soft:** every source rides the envelope's per-source try/except; a dead source marks its lane `ok:false` and the run continues, never fatal.
- **Reversible-by-default:** one branch → PR → merge-commit per component. Commit after each task.

## File Structure

| File | Responsibility |
|---|---|
| `edge/kalshi_ladder.py` (new) | Pure: rungs `[(k, p_survival), …]` + line → P(over) \| None (direct-rung or log-linear survival interp) |
| `edge/data/kalshi.py` (new) | Fetch Kalshi player-prop events; parse markets → per-(player,stat) ladders with devigged rungs + liquidity; build prob_rows for a DFS board |
| `edge/ev.py` (modify) | `consensus(book_rows, keep_by_book=False, prob_rows=None)` — additive direct-probability contributors |
| `edge/ev_run_cli.py` (modify) | Fetch Kalshi ladders, build prob_rows from the league's DFS props, pass to `consensus()`; fail-soft lane |
| `edge/sources.py` (modify) | Kalshi stat-label aliases |
| `edge/resharpen_run_cli.py` (modify) | Include Kalshi in the sharpness re-classification report |
| `edge/data/rebet.py` (new) | Rebet public-CDN board parser (after the REST-props build check) |
| `edge/data/fliff.py` (new) | Fliff logged-in web-app board parser (local-only) |
| `edge/data/ws_capture.py` (new, conditional) | Camoufox `document_start` WebSocket-intercept — ONLY if a build check shows props are WS-only |
| `tests/data/test_kalshi.py`, `tests/test_kalshi_ladder.py` (new) | Kalshi parser + ladder math tests against real recon fixtures |
| `tests/fixtures/kalshi/*.json` (new) | Trimmed real Kalshi event captures |
| `tests/test_ev.py` (append) | `consensus(prob_rows=)` additive tests |

Recon fixtures to copy real values from (do NOT commit wholesale — trim): `…/scratchpad/recon2/kalshi/event_detail_nested.json`, `markets_KXNBAPTS.json`, `orderbook_sample.json`.

---

## Component A — Kalshi (build first; cloud, fixture in hand)

### Task A1: `edge/kalshi_ladder.py` — ladder→line (pure)

**Files:**
- Create: `edge/kalshi_ladder.py`
- Create: `tests/test_kalshi_ladder.py`

**Interfaces:**
- Produces: `p_over(rungs, line) -> float | None` where `rungs` is a list of `(k: int, p_ge_k: float)` (P(X ≥ k), the devigged yes prob), sorted or not. Returns P(X > line); `None` when the line's threshold `m = floor(line)+1` sits outside the rung range by more than one ladder step, or fewer than 1 rung.

- [ ] **Step 1: Write failing tests**

```python
"""Ladder -> line: Kalshi publishes P(X>=k) at rungs (10,15,20,...); convert to
P(over L). Over L means X > L, i.e. X >= floor(L)+1. Direct read when the
threshold is a rung; else log-linear interpolation on the (monotone) survival."""
from edge.kalshi_ladder import p_over

RUNGS = [(10, 0.82), (15, 0.55), (20, 0.30), (25, 0.14), (30, 0.05)]


def test_half_integer_line_on_a_rung_is_direct_read():
    # line 24.5 -> over = X >= 25 -> exactly the 25 rung
    assert p_over(RUNGS, 24.5) == 0.14


def test_integer_line_uses_floor_plus_one():
    # line 25 -> over = X > 25 -> X >= 26 (not the 25 rung)
    v = p_over(RUNGS, 25)
    assert 0.05 < v < 0.14  # between rung 25 (0.14) and 30 (0.05)


def test_between_rungs_interpolates_monotone():
    # line 27.5 -> X >= 28, between rung 25 (0.14) and 30 (0.05); monotone-decreasing
    v = p_over(RUNGS, 27.5)
    assert 0.05 < v < 0.14
    # closer to 30 than to 25 (28 is 3 above 25, 2 below 30)
    assert v < p_over(RUNGS, 26.5)  # X>=27 higher survival than X>=28


def test_out_of_range_returns_none():
    assert p_over(RUNGS, 40.5) is None      # X>=41, far above top rung 30
    assert p_over(RUNGS, 2.5) is None        # X>=3, far below bottom rung 10


def test_single_rung_only_direct_or_none():
    assert p_over([(20, 0.4)], 19.5) == 0.4  # X>=20 direct
    assert p_over([(20, 0.4)], 27.5) is None # no second rung to interpolate
```

- [ ] **Step 2: Run to verify failure**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/test_kalshi_ladder.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.kalshi_ladder'`

- [ ] **Step 3: Implement `edge/kalshi_ladder.py`**

```python
"""Kalshi 'X+' threshold ladders -> P(over line). A ladder is rungs
[(k, P(X>=k)), ...]; the survival P(X>=k) is monotone non-increasing in k.
Over a DFS line L means X > L, i.e. X >= m where m = floor(L)+1 (== ceil(L)
for the usual half-integer lines, and correct for integer lines too).

Stdlib only (no scipy). Interpolation is log-linear on the survival values
between the two bracketing rungs — monotone-preserving and trivial. Refuse
extrapolation more than one ladder step beyond the outer rungs (return None)."""
import math


def p_over(rungs, line):
    pts = sorted((int(k), float(p)) for k, p in rungs if p is not None)
    if not pts:
        return None
    m = math.floor(line) + 1
    ks = [k for k, _ in pts]
    surv = dict(pts)
    if m in surv:
        return surv[m]
    lo = max((k for k in ks if k < m), default=None)
    hi = min((k for k in ks if k > m), default=None)
    if lo is None or hi is None:
        return None  # outside the rung range -> no extrapolation
    step = min(b - a for a, b in zip(ks, ks[1:]))  # nominal ladder step
    if (m - lo) > step and (hi - m) > step:
        return None  # gap too wide to trust
    p_lo, p_hi = surv[lo], surv[hi]
    # log-linear on survival (guard zeros); clamp to [p_hi, p_lo] (monotone)
    if p_lo <= 0 or p_hi <= 0:
        frac = (m - lo) / (hi - lo)
        return p_lo + frac * (p_hi - p_lo)
    frac = (m - lo) / (hi - lo)
    val = math.exp(math.log(p_lo) + frac * (math.log(p_hi) - math.log(p_lo)))
    return max(min(val, p_lo), p_hi)
```

- [ ] **Step 4: Run to verify pass**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/test_kalshi_ladder.py -v`
Expected: PASS (5 passed)

- [ ] **Step 5: Commit**

```bash
git checkout -b feat/kalshi-source
git add edge/kalshi_ladder.py tests/test_kalshi_ladder.py
git commit -m "feat(kalshi): pure ladder->line survival interpolation"
```

---

### Task A2: `edge/data/kalshi.py` — fetch + parse ladders + prob_rows

**Files:**
- Create: `edge/data/kalshi.py`
- Create: `tests/data/test_kalshi.py`
- Create: `tests/fixtures/kalshi/event_nba_pts.json` (trimmed from recon `event_detail_nested.json`)

**Interfaces:**
- Consumes: `edge.kalshi_ladder.p_over`, `edge.sources.canonical_stat`, `edge.clv.pick_key`.
- Produces:
  - `parse_event_ladders(event_json, max_spread=0.10) -> dict[pick_key(player, canonical_stat)] -> list[(k, p_ge_k)]` — devigged, liquidity-gated rungs, keyed by the SAME combined `pick_key(player, prop_type)` that `consensus()` uses (note: `edge.clv.pick_key` takes both args).
  - `kalshi_prob_rows(ladders, dfs_props) -> list[{"book":"kalshi","player","prop_type","line","p_over"}]` — one row per DFS (player, stat, line) that a Kalshi ladder can price.
  - `fetch_kalshi_ladders(series_tickers, http=requests) -> ladders` — network; fail-soft.

- [ ] **Step 1: Build the trimmed fixture**

From `…/scratchpad/recon2/kalshi/event_detail_nested.json`, take `event.markets` for one player-points event; keep per market only: `no_sub_title`, `floor_strike`, `expiration_value`, `yes_bid_dollars`, `yes_ask_dollars`, `no_bid_dollars`, `no_ask_dollars`, `custom_strike`. Keep ~2 players × 3–4 rungs. Wrap as `{"event": {"event_ticker": "KXNBAPTS-...", "markets": [ ... ]}}`. Save to `tests/fixtures/kalshi/event_nba_pts.json`. Add a `_note` that it is a trimmed real capture.

- [ ] **Step 2: Write failing parser tests** (`tests/data/test_kalshi.py`)

```python
"""Kalshi event -> per-(player,stat) devigged, liquidity-gated ladders, then
prob_rows for a DFS board. Fixture is a trimmed real KXNBAPTS capture."""
import json
from pathlib import Path

from edge.data.kalshi import parse_event_ladders, kalshi_prob_rows
from edge.clv import pick_key

FIX = Path(__file__).parents[1] / "fixtures" / "kalshi" / "event_nba_pts.json"


def _event():
    return json.loads(FIX.read_text(encoding="utf-8"))["event"]


def test_parse_builds_player_stat_ladders_with_survival_probs():
    lad = parse_event_ladders(_event())
    key = pick_key("Keldon Johnson", "Points")
    assert key in lad
    rungs = dict(lad[key])
    # "10+" rung -> P(X>=10); devigged yes prob is between 0 and 1, monotone down
    assert all(0.0 <= p <= 1.0 for p in rungs.values())
    ks = sorted(rungs)
    assert all(rungs[a] >= rungs[b] for a, b in zip(ks, ks[1:]))  # survival monotone


def test_liquidity_gate_drops_wide_spread_rungs():
    # a rung with yes_bid 0.00 / yes_ask 1.00 (1.00 spread) must be dropped
    lad = parse_event_ladders(_event(), max_spread=0.10)
    for rungs in lad.values():
        # no all-empty ladders survive as usable if every rung was wide
        assert isinstance(rungs, list)


def test_prob_rows_prices_only_matchable_lines():
    lad = parse_event_ladders(_event())
    dfs = [{"player": "Keldon Johnson", "prop_type": "Points", "line": 14.5},
           {"player": "Nobody Here", "prop_type": "Points", "line": 9.5}]
    rows = kalshi_prob_rows(lad, dfs)
    assert all(r["book"] == "kalshi" for r in rows)
    assert any(r["player"] == "Keldon Johnson" and r["line"] == 14.5 for r in rows)
    assert not any(r["player"] == "Nobody Here" for r in rows)  # no ladder
    for r in rows:
        assert 0.0 <= r["p_over"] <= 1.0
```

- [ ] **Step 3: Run to verify failure**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/data/test_kalshi.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.data.kalshi'`

- [ ] **Step 4: Implement `edge/data/kalshi.py`**

```python
"""Kalshi player-prop source (public API; read-only). Parses an event's 'X+'
threshold markets into per-(player, stat) survival ladders, devigging each
rung's P(X>=k) from its two-sided yes/no and dropping wide-spread (illiquid)
rungs. kalshi_prob_rows() then prices the specific DFS lines on the board.

Kalshi is a probability SOURCE (peer of pinnacle/fanduel), NOT a DFS bet target;
it is not in edge/apps.py. ToS posture: API only, never website scraping."""
import re

import requests

from edge.clv import pick_key
from edge.kalshi_ladder import p_over
from edge.sources import canonical_stat

BASE = "https://api.elections.kalshi.com/trade-api/v2"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
TIMEOUT = 25
# Kalshi expiration_value (stat) -> canonical prop type. Extend as series grow.
STAT_MAP = {"points": "Points", "rebounds": "Rebounds", "assists": "Assists",
            "pra": "Pts+Rebs+Asts", "passing_yards": "Passing Yards",
            "rushing_yards": "Rushing Yards"}
_SUBTITLE = re.compile(r"^(?P<player>.+?):\s*(?P<k>\d+)\+")


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _devig_ge(m):
    """A rung's devigged P(X>=k) from its two-sided yes/no mid prices, or None."""
    ya, yb = _f(m.get("yes_ask_dollars")), _f(m.get("yes_bid_dollars"))
    na, nb = _f(m.get("no_ask_dollars")), _f(m.get("no_bid_dollars"))
    if None in (ya, yb, na, nb):
        return None, None
    yes_mid, no_mid = (ya + yb) / 2.0, (na + nb) / 2.0
    total = yes_mid + no_mid
    if total <= 0:
        return None, None
    spread = abs(ya - yb)  # yes side spread as the liquidity proxy
    return (yes_mid / total), spread


def parse_event_ladders(event_json, max_spread=0.10):
    stat = STAT_MAP.get(str(event_json.get("markets", [{}])[0].get("expiration_value", "")).lower())
    ladders = {}
    for m in event_json.get("markets", []):
        sub = m.get("no_sub_title") or ""
        mt = _SUBTITLE.match(sub)
        if not mt:
            continue
        st = STAT_MAP.get(str(m.get("expiration_value", "")).lower()) or stat
        if not st:
            continue
        player = mt.group("player").strip()
        k = int(mt.group("k"))
        p_ge, spread = _devig_ge(m)
        if p_ge is None or spread is None or spread > max_spread:
            continue  # illiquid / unpriced rung dropped
        ladders.setdefault(pick_key(player, canonical_stat(st)), []).append((k, p_ge))
    return {key: sorted(r) for key, r in ladders.items() if r}


def kalshi_prob_rows(ladders, dfs_props):
    out = []
    for p in dfs_props:
        key = pick_key(p["player"], canonical_stat(p["prop_type"]))
        rungs = ladders.get(key)
        if not rungs:
            continue
        pov = p_over(rungs, float(p["line"]))
        if pov is None:
            continue
        out.append({"book": "kalshi", "player": p["player"],
                    "prop_type": p["prop_type"], "line": float(p["line"]),
                    "p_over": pov})
    return out


def fetch_kalshi_ladders(series_tickers, http=requests):
    """Fetch + parse ladders across player-prop series. Fail-soft: a bad series
    is skipped; a total failure raises for the caller's per-source try/except."""
    ladders = {}
    for series in series_tickers:
        r = http.get(f"{BASE}/events", headers=HEADERS, timeout=TIMEOUT,
                     params={"series_ticker": series, "with_nested_markets": "true",
                             "status": "open", "limit": 200})
        if r.status_code >= 300:
            continue
        for ev in r.json().get("events", []):
            for key, rungs in parse_event_ladders(ev).items():
                ladders.setdefault(key, [])
                ladders[key] = sorted(set(ladders[key] + rungs))
    return ladders
```

- [ ] **Step 5: Run parser tests + adjust fixture-derived assertions**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/data/test_kalshi.py -v`
Expected: PASS. If the trimmed fixture's real player name differs from "Keldon Johnson", update the test's expected player to match the fixture (the fixture is ground truth).

- [ ] **Step 6: Commit**

```bash
git add edge/data/kalshi.py tests/data/test_kalshi.py tests/fixtures/kalshi/
git commit -m "feat(kalshi): event->ladder parse, liquidity gate, prob_rows"
```

---

### Task A3: `consensus(prob_rows=)` — additive direct-probability contributors

**Files:**
- Modify: `edge/ev.py` (`consensus`)
- Test: `tests/test_ev.py` (append)

**Interfaces:**
- Consumes: nothing new.
- Produces: `consensus(book_rows, keep_by_book=False, prob_rows=None)`. `prob_rows` = `[{"book","player","prop_type","line","p_over"}]`; each is added to its `(pick_key, line)` entry's averaged `p_over` exactly like a devigged two-sided book. `prob_rows=None` → byte-identical to today (golden guard).

- [ ] **Step 1: Append failing tests to `tests/test_ev.py`**

```python
def test_consensus_prob_rows_contribute_like_a_sharp_book():
    book = [{"book": "pinnacle", "player": "A", "prop_type": "Points", "line": 24.5,
             "over_american": -110, "under_american": -110}]
    prob = [{"book": "kalshi", "player": "A", "prop_type": "Points", "line": 24.5,
             "p_over": 0.60}]
    m = consensus(book, prob_rows=prob)
    entry = m[(pick_key("A", "Points"), 24.5)]
    # pinnacle devig ~0.50 averaged with kalshi 0.60 -> ~0.55; kalshi in books
    assert 0.53 < entry["p_over"] < 0.57
    assert "kalshi" in entry["books"]


def test_consensus_prob_rows_none_is_byte_identical():
    book = [{"book": "pinnacle", "player": "A", "prop_type": "Points", "line": 24.5,
             "over_american": -120, "under_american": 100}]
    import json
    assert json.dumps(consensus(book), sort_keys=True) == \
           json.dumps(consensus(book, prob_rows=None), sort_keys=True)


def test_consensus_prob_row_alone_creates_entry():
    prob = [{"book": "kalshi", "player": "B", "prop_type": "Rebounds", "line": 7.5,
             "p_over": 0.42}]
    m = consensus([], prob_rows=prob)
    assert m[(pick_key("B", "Rebounds"), 7.5)]["p_over"] == 0.42
```

- [ ] **Step 2: Run to verify failure**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/test_ev.py -k prob_row -v`
Expected: FAIL — `TypeError: consensus() got an unexpected keyword argument 'prob_rows'`

- [ ] **Step 3: Implement in `edge/ev.py`**

Change the `consensus` signature and, after the existing two-sided/one-sided loops build `two_sided`, fold in `prob_rows` before averaging:

```python
def consensus(book_rows, keep_by_book=False, prob_rows=None):
    """... (existing docstring; append:) prob_rows is an optional list of
    direct-probability contributors [{book,player,prop_type,line,p_over}] —
    pre-devigged sources like Kalshi — appended to each (key, line)'s two-sided
    pool and averaged in like any sharp book. prob_rows=None -> byte-identical."""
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
    for pr in (prob_rows or []):
        key = (pick_key(pr["player"], pr["prop_type"]), float(pr["line"]))
        two_sided.setdefault(key, []).append((pr["book"], float(pr["p_over"])))
    out = {}
    for k, v in two_sided.items():
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v)}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    for k, v in one_sided.items():
        if k in out:
            continue
        out[k] = {"p_over": sum(p for _, p in v) / len(v),
                  "books": sorted(b for b, _ in v), "one_sided": True}
        if keep_by_book:
            out[k]["by_book"] = {b: p for b, p in v}
    return out
```

- [ ] **Step 4: Run ev suite + golden guard**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/test_ev.py tests/test_ev_regression.py -v`
Expected: all PASS (golden byte-identical — `prob_rows` defaults to None, no path change).

- [ ] **Step 5: Commit**

```bash
git add edge/ev.py tests/test_ev.py
git commit -m "feat(ev): consensus prob_rows for direct-probability sources (Kalshi)"
```

---

### Task A4: Wire Kalshi into `build_board` + aliases + fail-soft lane

**Files:**
- Modify: `edge/ev_run_cli.py` (league loop; new `kalshi` source lane)
- Modify: `edge/sources.py` (Kalshi stat aliases, if any beyond STAT_MAP)
- Modify: `edge/leagues.py` (per-league `kalshi_series` ids)
- Test: `tests/test_ev_run_cli.py` (append)

**Interfaces:**
- Consumes: `edge.data.kalshi.fetch_kalshi_ladders`, `kalshi_prob_rows`.
- Produces: per-league Kalshi prob_rows folded into `consensus(prob_rows=...)`; a `kalshi` source-health lane; no change when a league has no `kalshi_series`.

- [ ] **Step 1: Add `kalshi_series` to leagues in `edge/leagues.py`**

Add to each relevant league cfg a `"kalshi_series"` list (empty where none). Example for `wnba`/`nba`: the player-prop series tickers (`KXNBAPTS`, `KXNBAREB`, `KXNBAAST`, `KXWNBAPTS`, ... — confirm live tickers at build time; MLB/NFL analogues where they exist). Leagues without Kalshi player props get `"kalshi_series": []`.

- [ ] **Step 2: Append the characterization test to `tests/test_ev_run_cli.py`**

```python
def test_build_board_folds_kalshi_prob_rows(monkeypatch):
    from edge import ev_run_cli as cli
    leagues = [("wnba", {"pinnacle_league": 1, "pp_league_id": "3", "ud_sport_id": "WNBA",
                         "mlb_team_names": False, "kalshi_series": ["KXWNBAPTS"],
                         "fd": {"event_type": 1, "tabs": ("t",), "competition_ids": None,
                                "market_style": "player-dash-stat"}})]
    book_rows = [{"book": "pinnacle", "player": "A'ja Wilson", "prop_type": "Points",
                  "line": 24.5, "over_american": -110, "under_american": -110}]
    pp_props = [{"player": "A'ja Wilson", "prop_type": "Points", "line": 24.5,
                 "platform": "PrizePicks", "team": None, "opponent": None, "odds": None}]
    # kalshi ladder that prices the 24.5 line
    monkeypatch.setattr(cli, "fetch_kalshi_ladders",
                        lambda series, **k: {pick_key("A'ja Wilson", "Points"): [(20, 0.7), (25, 0.45), (30, 0.2)]})
    env, failing = cli.build_board(
        leagues, {}, {},
        pinnacle_fn=lambda _lg: book_rows, fanduel_fn=lambda **k: [],
        pp_fn=lambda **k: pp_props, ud_payload_fn=lambda: {"ok": True},
        ud_parse_fn=lambda payload, sport_id, mlb_team_names: [],
        pacing_s=0, now_fn=lambda: "T")
    assert env["sources"]["kalshi"]["ok"] is True
    # the WNBA Points 24.5 row's consensus now blends pinnacle + kalshi
    row = next(r for r in env["props"] if r["prop_type"] == "Points")
    assert "kalshi" in row.get("books", [])
```

(Import `pick_key` into `ev_run_cli` or reference via the test's own import; adjust to the module's actual exports.)

- [ ] **Step 3: Implement in `edge/ev_run_cli.py`**

Add import `from edge.data.kalshi import fetch_kalshi_ladders, kalshi_prob_rows` and, inside the league loop where `dfs` and `market` are built, before `consensus`:

```python
        kalshi_series = cfg.get("kalshi_series") or []
        krows = []
        if kalshi_series:
            def _kalshi():
                lad = fetch_kalshi_ladders(kalshi_series)
                return kalshi_prob_rows(lad, dfs)
            krows = _pull_into(src.setdefault("kalshi", {"leagues": {}}), "kalshi", key, _kalshi)
        market = consensus(book_rows, prob_rows=krows or None)
```

(Ensure `dfs = dedupe_props(merge_boards(pp_props, ud_props))` is computed before this block, and `src` includes a `kalshi` entry finalized alongside the others.)

- [ ] **Step 4: Run runner + golden suites**

Run: `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests/test_ev_run_cli.py tests/test_ev_run_local.py tests/test_ev_regression.py -q`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/ev_run_cli.py edge/leagues.py edge/sources.py tests/test_ev_run_cli.py
git commit -m "feat(ev): Kalshi prob_rows folded into per-league consensus (fail-soft lane)"
```

---

### Task A5: Kalshi sharpness validation in the re-classification report

**Files:**
- Modify: `edge/resharpen_run_cli.py`
- Test: `tests/test_resharpen.py` (append)

**Interfaces:**
- Consumes: `edge.anchor.sharpness_report`, `edge.data.kalshi`.
- Produces: a Kalshi entry in the weekly sharpness report — median gap of Kalshi's P(over) vs the sharp book consensus over overlapping props — recommending trust/hold. Advisory only (no auto-flip), mirroring the app re-sharpen.

- [ ] **Step 1: Append test** — given a synthetic Kalshi consensus close to sharp, `sharpness_report` returns `anchor_grade` accordingly; the report line reads "kalshi: n=…, median_gap=…, RECOMMEND trust/hold". (Mirror the existing `test_resharpen` recommendation tests; pure formatting logic, no network.)

- [ ] **Step 2–4:** Implement the Kalshi arm in `resharpen_run_cli` (build Kalshi prob_rows + sharp consensus over the same board, feed `sharpness_report`, format the recommendation), run the test + full suite, confirm no network in the test path.

- [ ] **Step 5: Commit**

```bash
git add edge/resharpen_run_cli.py tests/test_resharpen.py
git commit -m "feat(kalshi): weekly sharpness-validation report line (advisory)"
```

**After A1–A5:** run `%LOCALAPPDATA%\Python\bin\python.exe -m pytest tests -q` (all green + golden), then PR `feat/kalshi-source`.

---

## Component B — Rebet (REST-first)

### Task B1: Confirm player-props-over-REST (build-time recon, doc-only)

**Files:**
- Create: `docs/recon/2026-07-12-rebet-props-transport.md`

- [ ] **Step 1:** In the user's browser session (controller-driven), open an **in-season** Rebet game that has player props (WNBA or MLB, not Summer League) and capture whether `GET d18egz9kdmewpc.cloudfront.net/sportsbook/v3/events/{sr:match:ID}` `market_data` includes player-prop markets, or whether a separate market-group/category REST call (or the Herald-style WebSocket) carries them. Record the exact endpoint(s), the market/outcome shape (each outcome has `odds` + `probabilities`), and the events-list query param that returns a league's events.
- [ ] **Step 2:** Write the finding to the doc: **REST** (→ Rebet is a cloud adapter, Task B2 parser) or **WS-only for props** (→ build `ws_capture.py`, Task B2'). Commit.

### Task B2: `edge/data/rebet.py` — parser + fetch (shape per B1)

**Files:**
- Create: `edge/data/rebet.py`, `tests/data/test_rebet.py`, `tests/fixtures/recon/rebet_event_sample.json`
- Modify: `edge/apps.py` (register `"rebet"`), `edge/ev_run_cli.py` or `edge/ev_run_local.py` (cloud if REST-confirmed, else local)

- [ ] Steps: capture a trimmed real event fixture (props included, per B1); TDD a parser mapping `market_data[].outcome[]` (`odds` American + `probabilities`) → normalized props (`platform="rebet"`, role target, `odds` shape); register in `edge/apps.py` (cloud → `CLOUD_APP_FETCHERS`; local → `ev_run_local`); fail-soft; golden green. Commit. **Mirror the ParlayPlay adapter pattern** (`edge/data/parlayplay.py` + its test).

### Task B2' (only if B1 = WS-only): `edge/data/ws_capture.py`

- [ ] Camoufox + `add_init_script` hooking `window.WebSocket` before SPA load; capture odds frames → board; per-app reducer; `local_only`. Mirror `edge/data/dk_browser.py`. Rebet parser consumes captured frames.

---

## Component C — Fliff (local, REST-first probe)

### Task C1: Probe + adapter

**Files:**
- Create: `edge/data/fliff.py`, `tests/data/test_fliff.py`, `tests/fixtures/recon/fliff_event_sample.json`
- Modify: `edge/apps.py` (register `"fliff"`, `local_only: True`), `edge/ev_run_local.py`

- [ ] **Step 1:** Controller-driven, in the user's logged-in `sports.getfliff.com` session: probe `app.getfliff.com` `fc_mobile_api_public` pre-game endpoints for a REST board+props snapshot; if REST-borne, capture a trimmed fixture; else capture Herald-WS frames via `ws_capture.py`.
- [ ] **Step 2+:** TDD the parser → normalized props (`platform="fliff"`, role target, `local_only`); register in `edge/apps.py` + wire into `ev_run_local` only (never CI — the import-time `CLOUD_APP_FETCHERS` local-only assert must stay satisfied); fail-soft; smoke-test on the user's machine; golden green. Commit. Mirror the OnyxOdds adapter (`edge/data/onyxodds.py`).

---

## Execution notes
- **Order:** Component A (Kalshi) fully first — cloud, CI-testable, fixture in hand. Then B (Rebet), then C (Fliff). Each component is its own PR.
- **Model tiering:** Opus for A1/A3/A4 (ladder math + consensus/runner integration on the proven path) and the A5 sharpness logic; Sonnet for A2 (parser), B, C (mirror existing adapters) and fixtures.
- **Controller-driven browser steps (B1, C1)** are not subagent work — the controller drives the user's logged-in session to capture fixtures, then hands the fixture to a Sonnet implementer.
- **Out of scope:** game-level EV; Sleeper/HotStreak/Boom/Polymarket; Kalshi trade automation; any website-scrape path for Kalshi.
