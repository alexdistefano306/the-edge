# Dispersion-Prior Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the hand-set `DISPERSION` priors in `edge/lines.py` with values fitted from realized outcomes, so line-gap translated probabilities (and their edges) are trustworthy at full weight.

**Architecture:** Zero new capture infrastructure — every EV board is already archived to Vercel Blob at `ev/archive/<stamp>.json` by `scripts/publish-ev-blob.mjs`. A new pure module (`edge/calib.py`) extracts each date's *closing* two-sided consensus rows from those archives (last snapshot of the ET date wins, CLV-style), joins them to realized box-score stats (MLB via the existing `edge/data/mlb.py`; WNBA via a new fetcher), and fits the per-prop dispersion `c` (sd = c·√mu) with a unified variance-ratio estimator. A thin CLI + a weekly workflow commit a report to `docs/calibration/`; updating the `DISPERSION` dict stays a human-reviewed follow-up PR guided by the report's ready-to-paste block.

**Tech Stack:** Pure Python (stdlib only — `math`, `json`, `statistics`, `zoneinfo`, `urllib`/`requests` as already used), pytest, GitHub Actions, Vercel Blob (existing token), MLB statsapi (existing), WNBA CDN JSON (recon-gated).

## Global Constraints

- **No scipy / numpy** — not in `requirements.txt`; all math is stdlib (mirrors `edge/lines.py`).
- **100% free** — no paid APIs; WNBA stats must come from a free endpoint (candidates in Task 3) or WNBA is deferred like tennis.
- **Tennis is OUT of v1** — ~6 rows/day and no verified free per-match stat feed; `"Total Games": 1.15` stays a documented prior.
- **Pure parsers / thin fetchers, fail-soft at the call site** — module style copied from `edge/data/fanduel.py`.
- **Windows dev box:** run pytest via `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest` (bare `python` on PATH is a broken WindowsApps stub). CI uses `python` normally.
- **Do not edit `edge/lines.py` `DISPERSION` values in this plan** — the fitted values land in a separate follow-up PR once gates pass (sample sizes need ~1–3 weeks of archives; WNBA archives only began 2026-07-11).
- Branch → PR → merge-commit, per standing preference. Commit after every task.
- Board archive facts the code relies on: stamps look like `ev/archive/2026-07-11T16-46-15-926Z.json` (from `new Date().toISOString().replace(/[:.]/g, "-")`); board rows with `line_match: true` carry `player`, `prop_type`, `line`, `consensus_p` (P(over) at the book's line), `books`, and (since schema v2) `league` — absent `league` means `"mlb"`.

---

### Task 1: Closing-consensus extraction (`edge/calib.py` core)

**Files:**
- Create: `edge/calib.py`
- Test: `tests/test_calib.py`

**Interfaces:**
- Consumes: nothing from other tasks (board dicts are plain JSON).
- Produces: `stamp_to_et_date(pathname) -> str | None` ("YYYY-MM-DD" ET or None if no stamp), `closing_consensus(boards_by_path) -> dict[date][obs_key] -> obs` where `obs_key = f"{league}|{player.lower()}|{prop_type}|{line}"` and `obs = {"date", "league", "player", "prop_type", "line", "p_over"}`. Later tasks rely on these exact names.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_calib.py
"""Calibration pipeline: closing-consensus extraction from ev/archive snapshots,
box-score grading joins, and dispersion fitting. All pure; fetchers are the
runners' problem."""
from edge.calib import stamp_to_et_date, closing_consensus


def _board(props):
    return {"schema_version": 2, "props": props, "sources": {}, "unmatched_count": 0}


def _row(player, prop, line, p, league="wnba", line_match=True, **kw):
    r = {"player": player, "prop_type": prop, "line": line, "consensus_p": p,
         "line_match": line_match, "books": ["fanduel"], "side": "over"}
    if league is not None:
        r["league"] = league
    r.update(kw)
    return r


def test_stamp_to_et_date_converts_utc_evening_to_same_et_day():
    # 16:46 UTC on Jul 11 is 12:46 ET — same calendar day.
    assert stamp_to_et_date("ev/archive/2026-07-11T16-46-15-926Z.json") == "2026-07-11"


def test_stamp_to_et_date_rolls_utc_early_morning_back_one_et_day():
    # 02:30 UTC Jul 12 is 22:30 ET Jul 11 — the closing snapshot of the 11th.
    assert stamp_to_et_date("ev/archive/2026-07-12T02-30-00-000Z.json") == "2026-07-11"


def test_stamp_to_et_date_rejects_non_archive_paths():
    assert stamp_to_et_date("ev/ev_board.json") is None


def test_closing_consensus_last_snapshot_of_the_day_wins():
    early = _board([_row("A'ja Wilson", "Points", 24.5, 0.48)])
    late = _board([_row("A'ja Wilson", "Points", 24.5, 0.52)])
    out = closing_consensus({
        "ev/archive/2026-07-11T16-00-00-000Z.json": early,
        "ev/archive/2026-07-11T23-00-00-000Z.json": late,
    })
    obs = out["2026-07-11"]["wnba|a'ja wilson|Points|24.5"]
    assert obs["p_over"] == 0.52
    assert obs["player"] == "A'ja Wilson" and obs["line"] == 24.5


def test_closing_consensus_keeps_row_that_vanished_from_later_snapshot():
    # DFS pulls props at lock; the last snapshot CONTAINING the row is its close.
    early = _board([_row("A'ja Wilson", "Points", 24.5, 0.48),
                    _row("Angel Reese", "Rebounds", 11.5, 0.55)])
    late = _board([_row("A'ja Wilson", "Points", 24.5, 0.52)])
    out = closing_consensus({
        "ev/archive/2026-07-11T16-00-00-000Z.json": early,
        "ev/archive/2026-07-11T23-00-00-000Z.json": late,
    })
    assert out["2026-07-11"]["wnba|angel reese|Rebounds|11.5"]["p_over"] == 0.55


def test_closing_consensus_skips_gap_and_informational_rows():
    b = _board([
        _row("A'ja Wilson", "Points", 34.5, 0.31, line_match=False, line_gap=True),
        _row("Angel Reese", "Rebounds", 13.5, None, line_match=False),
        _row("Angel Reese", "Rebounds", 11.5, 0.55),
    ])
    out = closing_consensus({"ev/archive/2026-07-11T16-00-00-000Z.json": b})
    assert list(out["2026-07-11"]) == ["wnba|angel reese|Rebounds|11.5"]


def test_closing_consensus_defaults_missing_league_to_mlb():
    b = _board([_row("Shohei Ohtani", "Total Bases", 1.5, 0.53, league=None)])
    out = closing_consensus({"ev/archive/2026-07-09T20-00-00-000Z.json": b})
    assert "mlb|shohei ohtani|Total Bases|1.5" in out["2026-07-09"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'edge.calib'`

- [ ] **Step 3: Write the implementation**

```python
# edge/calib.py
"""Dispersion calibration (pure): fit the per-prop c in sd = c*sqrt(mu) that
edge/lines.py currently carries as hand-set priors, from archived closing
consensus vs realized box scores. Capture already exists — publish-ev-blob.mjs
archives every board to ev/archive/<stamp>.json — so this module only reads.

Closing = the last snapshot of the ET date that still contains the row (DFS apps
pull props at lock), same rationale as edge/clv.py's closing_lines over lines/*.
Only line_match rows enter: they are the book's own two-sided devigged price at
its own line — the one anchor that needs no model."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

_ET = ZoneInfo("America/New_York")
# publish-ev-blob.mjs stamps with toISOString().replace(/[:.]/g, "-").
STAMP_RE = re.compile(
    r"ev/archive/(\d{4})-(\d{2})-(\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d+)Z\.json$")


def stamp_to_et_date(pathname):
    """Archive path -> its ET calendar date, or None for non-archive paths."""
    m = STAMP_RE.search(str(pathname).replace("\\", "/"))
    if not m:
        return None
    y, mo, d, h, mi, s, _ms = (int(g) for g in m.groups())
    utc = datetime(y, mo, d, h, mi, s, tzinfo=timezone.utc)
    return utc.astimezone(_ET).date().isoformat()


def _obs_key(league, player, prop_type, line):
    return f"{league}|{str(player).lower().strip()}|{prop_type}|{line}"


def closing_consensus(boards_by_path):
    """{archive_path: board_dict} -> {et_date: {obs_key: observation}}. Later
    snapshots overwrite earlier ones per key; a row absent from later snapshots
    keeps its last-seen (closing) price. Gap/informational rows are excluded —
    their consensus_p is model output, not a market observation."""
    stamped = sorted((stamp_to_et_date(p), p) for p in boards_by_path
                     if stamp_to_et_date(p) is not None)
    out = {}
    for date, path in stamped:   # sort order = chronological within a date
        day = out.setdefault(date, {})
        for r in boards_by_path[path].get("props", []):
            if not r.get("line_match") or r.get("consensus_p") is None:
                continue
            league = r.get("league") or "mlb"   # pre-v2 boards are MLB-only
            day[_obs_key(league, r["player"], r["prop_type"], r["line"])] = {
                "date": date, "league": league, "player": r["player"],
                "prop_type": r["prop_type"], "line": float(r["line"]),
                "p_over": float(r["consensus_p"]),
            }
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add edge/calib.py tests/test_calib.py
git commit -m "feat(calib): closing-consensus extraction from ev archive snapshots"
```

---

### Task 2: Realized-stat maps + graded observations (MLB)

**Files:**
- Modify: `edge/calib.py` (append)
- Test: `tests/test_calib.py` (append)

**Interfaces:**
- Consumes: `closing_consensus` observations from Task 1; `day_stats`-shaped maps `{player_lower: {statKey: value}}` as produced by `edge/data/mlb.py::parse_boxscore_stats` (statsapi batting/pitching keys).
- Produces: `REALIZED = {league: {prop_type: fn(stats_dict) -> float | None}}` and `grade_observations(consensus_by_date, stats_by_date) -> (graded, misses)` where `graded` is a list of observations extended with `"actual"` (float) and `misses` counts players absent from box scores. Task 3 registers `"wnba"` into `REALIZED`; Task 4 consumes `graded`.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_calib.py`)

```python
from edge.calib import REALIZED, grade_observations


def test_mlb_realized_composites():
    stats = {"hits": 2, "runs": 1, "rbi": 3, "doubles": 1, "triples": 0,
             "homeRuns": 1, "totalBases": 7, "strikeOuts": 0, "stolenBases": 0}
    assert REALIZED["mlb"]["Hits+Runs+RBIs"](stats) == 6
    assert REALIZED["mlb"]["Singles"](stats) == 0          # 2 hits - 1 2B - 1 HR
    assert REALIZED["mlb"]["Total Bases"](stats) == 7
    assert REALIZED["mlb"]["Hits"](stats) == 2


def test_mlb_realized_returns_none_when_stat_keys_absent():
    # A pitcher's row has no batting keys; grading must drop, not zero-fill.
    assert REALIZED["mlb"]["Hits+Runs+RBIs"]({"strikeOuts": 7}) is None


def test_grade_observations_joins_and_counts_misses():
    consensus = {"2026-07-11": {
        "mlb|shohei ohtani|Total Bases|1.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Shohei Ohtani",
            "prop_type": "Total Bases", "line": 1.5, "p_over": 0.53},
        "mlb|scratched guy|Hits|0.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Scratched Guy",
            "prop_type": "Hits", "line": 0.5, "p_over": 0.55},
        "mlb|shohei ohtani|Unmapped Prop|1.5": {
            "date": "2026-07-11", "league": "mlb", "player": "Shohei Ohtani",
            "prop_type": "Unmapped Prop", "line": 1.5, "p_over": 0.50},
    }}
    stats = {"2026-07-11": {"shohei ohtani": {"hits": 2, "runs": 1, "rbi": 1,
                                              "doubles": 0, "triples": 0,
                                              "homeRuns": 1, "totalBases": 5}}}
    graded, misses = grade_observations(consensus, stats)
    assert len(graded) == 1
    assert graded[0]["actual"] == 5.0 and graded[0]["prop_type"] == "Total Bases"
    assert misses == {"player_missing": 1, "prop_unmapped": 1}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: FAIL with `ImportError: cannot import name 'REALIZED'`

- [ ] **Step 3: Write the implementation** (append to `edge/calib.py`)

Before coding, open `edge/data/mlb.py::parse_boxscore_stats` and confirm which statsapi keys it already carries through; extend its keeper-list in place if `runs`/`rbi`/`doubles`/`triples`/`homeRuns`/`stolenBases` are filtered out (they are standard statsapi batting keys). Pitcher props reuse the pitching keys the backtest already grades with (`strikeOuts` etc.).

```python
def _need(*keys):
    """Composite over statsapi keys; None (drop the row) when any key is absent —
    zero-filling would score a DNP as an under and bias c downward."""
    def fn(stats):
        vals = [stats.get(k) for k in keys]
        if any(v is None for v in vals):
            return None
        return float(sum(vals))
    return fn


def _singles(stats):
    vals = [stats.get(k) for k in ("hits", "doubles", "triples", "homeRuns")]
    if any(v is None for v in vals):
        return None
    return float(vals[0] - vals[1] - vals[2] - vals[3])


# Realized-value extractors per league/prop. Only prop types the translation
# layer actually prices are listed — calibrating a prop nobody translates is noise.
REALIZED = {
    "mlb": {
        "Hits+Runs+RBIs": _need("hits", "runs", "rbi"),
        "Total Bases": _need("totalBases"),
        "Hits": _need("hits"),
        "Singles": _singles,
        "Strikeouts": _need("strikeOuts"),
        "Stolen Bases": _need("stolenBases"),
    },
}


def grade_observations(consensus_by_date, stats_by_date):
    """Join closing observations to realized values. Returns (graded, misses):
    graded rows gain "actual"; misses tallies why rows dropped (a high
    player_missing count means the box-score source broke — surface it)."""
    graded, misses = [], {}
    for date, day in consensus_by_date.items():
        day_stats = stats_by_date.get(date) or {}
        for obs in day.values():
            fn = REALIZED.get(obs["league"], {}).get(obs["prop_type"])
            if fn is None:
                misses["prop_unmapped"] = misses.get("prop_unmapped", 0) + 1
                continue
            stats = day_stats.get(str(obs["player"]).lower().strip())
            if stats is None:
                misses["player_missing"] = misses.get("player_missing", 0) + 1
                continue
            actual = fn(stats)
            if actual is None:
                misses["stat_missing"] = misses.get("stat_missing", 0) + 1
                continue
            graded.append({**obs, "actual": actual})
    return graded, misses
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py tests/test_backtest.py -q` (the second file guards the `parse_boxscore_stats` keeper-list change if one was needed)
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add edge/calib.py tests/test_calib.py edge/data/mlb.py
git commit -m "feat(calib): realized-stat maps and graded-observation join (MLB)"
```

---

### Task 3: WNBA box scores (recon-gated fetcher + parser)

**Files:**
- Create: `edge/data/wnba.py`
- Create: `tests/data/fixtures/wnba_boxscore.json` (trimmed from the recon sample)
- Modify: `edge/calib.py` (register `"wnba"` in `REALIZED`)
- Test: `tests/data/test_wnba.py`

**Interfaces:**
- Consumes: nothing internal.
- Produces: `fetch_scoreboard(date) -> raw json`, `fetch_boxscore(game_id) -> raw json`, `parse_boxscore_stats(payload) -> {player_lower: {"points": int, "rebounds": int, "assists": int, "threes": int}}`, `wnba_day_stats(date) -> same shape merged across final games` — mirrors `edge/data/mlb.py`'s split. `REALIZED["wnba"]` maps the seven WNBA prop types onto those four keys.

- [ ] **Step 1: RECON (do this before writing the parser — the endpoint is unverified).** Probe these free candidates in order, from the local machine, for a date with completed games (e.g. 2026-07-10). Save the first working boxscore response to the scratchpad, then trim ~2 players/team into `tests/data/fixtures/wnba_boxscore.json`:
  1. `https://cdn.wnba.com/static/json/liveData/scoreboard/todaysScoreboard_10.json` and `https://cdn.wnba.com/static/json/liveData/boxscore/boxscore_{gameId}.json` (NBA liveData schema, league 10; a first probe from this machine returned empty — retry with a browser User-Agent header before discarding).
  2. `https://stats.wnba.com/stats/scoreboardv3?GameDate={date}&LeagueID=10` + `boxscoretraditionalv3` (needs `Referer: https://www.wnba.com/` + UA headers; often datacenter-blocked — if it works locally but not from CI, run WNBA grading only in the local loop and say so in the workflow comment).
  3. `https://data.wnba.com/data/10s/v2015/json/mobile_teams/wnba/2026/scores/{MM_DD}/...` mobile feeds (older but historically open).
  4. Fallback: Basketball-Reference box-score HTML (parse with `re`, no bs4 dependency) — last resort, slower and brittler.

  Record in the module docstring WHICH candidate won and any header requirements. If NONE work freely, stop this task, register nothing for `"wnba"`, and note in the report that WNBA joins tennis in the deferred bucket — do not force it.

- [ ] **Step 2: Write the failing tests**

```python
# tests/data/test_wnba.py
"""WNBA box scores for dispersion calibration. Parser is pure and fixture-tested;
the fixture is a trimmed real payload saved by the Task-3 recon."""
import json
from pathlib import Path

from edge.data.wnba import parse_boxscore_stats

FIXTURE = Path(__file__).parent / "fixtures" / "wnba_boxscore.json"


def test_parse_boxscore_stats_yields_name_keyed_counting_stats():
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    stats = parse_boxscore_stats(payload)
    assert stats, "fixture must yield at least one player"
    one = next(iter(stats.values()))
    assert set(one) == {"points", "rebounds", "assists", "threes"}
    assert all(k == k.lower().strip() for k in stats)


def test_parse_boxscore_stats_skips_dnp_players():
    # Adjust the field name to the real payload's DNP marker after recon
    # (liveData uses "played": "0" / a NOT_PLAYING status on the player entry).
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    stats = parse_boxscore_stats(payload)
    # The fixture must include one DNP player; assert they are absent.
    assert "dnp test player" not in stats
```

- [ ] **Step 3: Write the parser against the recon payload.** Reference implementation for the liveData schema (candidate 1) — adjust field names to whichever candidate the recon verified, and keep the docstring's gotcha list current:

```python
# edge/data/wnba.py
"""WNBA box scores (free CDN JSON) for dispersion calibration. <RECON NOTE:
name the winning endpoint + required headers here.> Parser is pure; fetchers
raise on failure (the calibration CLI catches per-date, fail-soft)."""
import requests

TIMEOUT = 25
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}
SCOREBOARD_URL = "https://cdn.wnba.com/static/json/liveData/scoreboard/todaysScoreboard_10.json"
BOXSCORE_URL = "https://cdn.wnba.com/static/json/liveData/boxscore/boxscore_{gid}.json"


def fetch_boxscore(game_id):
    r = requests.get(BOXSCORE_URL.format(gid=game_id), headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def parse_boxscore_stats(payload):
    """liveData boxscore -> {player_lower: {points, rebounds, assists, threes}}.
    DNP players (no minutes) are DROPPED — grading a scratch as 0 would bias c."""
    out = {}
    game = payload.get("game") or {}
    for side in ("homeTeam", "awayTeam"):
        for p in (game.get(side) or {}).get("players", []):
            s = p.get("statistics") or {}
            if p.get("played") in ("0", 0, False, None) and not s.get("minutes"):
                continue
            name = f"{p.get('firstName', '')} {p.get('familyName', '')}".lower().strip()
            if not name:
                continue
            out[name] = {"points": int(s.get("points", 0)),
                         "rebounds": int(s.get("reboundsTotal", 0)),
                         "assists": int(s.get("assists", 0)),
                         "threes": int(s.get("threePointersMade", 0))}
    return out
```

Then register the WNBA prop map in `edge/calib.py` (combos are sums of the four base keys):

```python
def _wnba(*keys):
    def fn(stats):
        vals = [stats.get(k) for k in keys]
        if any(v is None for v in vals):
            return None
        return float(sum(vals))
    return fn

REALIZED["wnba"] = {
    "Points": _wnba("points"), "Rebounds": _wnba("rebounds"),
    "Assists": _wnba("assists"), "3-Pointers Made": _wnba("threes"),
    "Pts+Rebs+Asts": _wnba("points", "rebounds", "assists"),
    "Pts+Rebs": _wnba("points", "rebounds"),
    "Pts+Asts": _wnba("points", "assists"),
    "Rebs+Asts": _wnba("rebounds", "assists"),
}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/data/test_wnba.py tests/test_calib.py -q`
Expected: all pass

- [ ] **Step 5: One live sanity check (local only, not a test):** `python -c "from edge.data.wnba import *; ..."` fetch yesterday's boxscore, print 3 players — confirm names match the PP/UD spelling style used in board keys (accents, suffixes). Note any mismatch pattern in the module docstring; name normalization beyond `lower().strip()` is deliberately out of scope until a real mismatch shows up in `misses["player_missing"]`.

- [ ] **Step 6: Commit**

```bash
git add edge/data/wnba.py tests/data/test_wnba.py tests/data/fixtures/wnba_boxscore.json edge/calib.py tests/test_calib.py
git commit -m "feat(calib): WNBA box-score source + realized-stat map"
```

---

### Task 4: The dispersion estimator (unified variance-ratio fixed point)

**Files:**
- Modify: `edge/calib.py` (append)
- Test: `tests/test_calib.py` (append)

**Interfaces:**
- Consumes: `graded` rows from Task 2 (`{"prop_type", "line", "p_over", "actual", ...}`); `phi_inv`, count-model helpers from `edge/lines.py` (import, do not copy).
- Produces: `fit_dispersion(graded, prop_type, c0=None) -> {"c", "n", "ci90", "iterations"} | None` and `fit_all(graded) -> {prop_type: result}`. Gates: `None` when n < 50; result carries `"provisional": True` when 50 ≤ n < 150.

**The estimator, stated once so the code below is reviewable:** the target quantity in every branch of `lines.py` is the variance ratio `c² = Var(X)/E[X]`. For each graded row, infer `mu` from the market's own (line, p_over) under the current `c` (Normal inversion for big lines — the same quadratic `_one_point_normal` solves; count-model bisection for lines < 4, reusing `lines._poisson`/`_neg_binomial` machinery), then estimate `ĉ² = mean((actual − mu)² / mu)` and iterate mu-inference with the new c until it moves < 1e-3 (the dependence of mu on c is weak; this converges in a handful of steps). Rows with `p_over` outside [0.08, 0.92] are excluded (tail inversion instability — same reasoning as the translation guards). The 90% CI is a 1000-resample bootstrap on the row set with a fixed seed.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_calib.py`)

```python
import math
import random

from edge.calib import fit_dispersion, fit_all


def _synthetic_rows(prop, mu, c, n, seed):
    """Rows whose (line, p_over) is EXACT for N(mu, c*sqrt(mu)) and whose actual
    is drawn from that same distribution — the estimator must recover c."""
    rng = random.Random(seed)
    rows = []
    sigma = c * math.sqrt(mu)
    for _ in range(n):
        line = round(mu + rng.uniform(-1.5, 1.5)) + 0.5
        z = (line - mu) / sigma
        p_over = 1.0 - 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
        actual = max(0.0, rng.gauss(mu, sigma))
        rows.append({"prop_type": prop, "line": line, "p_over": p_over,
                     "actual": actual, "league": "wnba", "player": "x",
                     "date": "2026-07-11"})
    return rows


def test_fit_dispersion_recovers_known_c_on_synthetic_normal_data():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=400, seed=7)
    fit = fit_dispersion(rows, "Points")
    assert fit is not None and fit["n"] == 400
    assert abs(fit["c"] - 1.35) < 0.15          # sampling noise at n=400
    lo, hi = fit["ci90"]
    assert lo < 1.35 < hi


def test_fit_dispersion_gates_small_samples():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=49, seed=7)
    assert fit_dispersion(rows, "Points") is None
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=80, seed=7)
    assert fit_dispersion(rows, "Points")["provisional"] is True


def test_fit_dispersion_excludes_tail_prices():
    rows = _synthetic_rows("Points", mu=16.0, c=1.35, n=200, seed=7)
    rows.append({"prop_type": "Points", "line": 30.5, "p_over": 0.01,
                 "actual": 12, "league": "wnba", "player": "x", "date": "2026-07-11"})
    assert fit_dispersion(rows, "Points")["n"] == 200


def test_fit_all_groups_by_prop_type():
    rows = (_synthetic_rows("Points", 16.0, 1.35, 200, 1)
            + _synthetic_rows("Rebounds", 7.0, 1.1, 200, 2))
    out = fit_all(rows)
    assert set(out) == {"Points", "Rebounds"}
    assert abs(out["Rebounds"]["c"] - 1.1) < 0.2
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: FAIL with `ImportError: cannot import name 'fit_dispersion'`

- [ ] **Step 3: Write the implementation** (append to `edge/calib.py`)

```python
import math
import random

from edge.lines import DISPERSION, DEFAULT_DISPERSION, phi_inv

MIN_FIT = 50          # below this, don't even report a number
MIN_TRUSTED = 150     # 50..149 -> provisional (report, don't ship)
P_BAND = (0.08, 0.92)  # tail inversions are unstable, same reasoning as lines.py
COUNT_LINE_MAX = 4.0  # lines below this invert through the count model


def _mu_from_price(line, p_over, c):
    """Invert the market's own (line, p) to the model's mu under dispersion c —
    the same distributional assumptions the translation layer prices with."""
    z = phi_inv(1.0 - p_over)
    if line >= COUNT_LINE_MAX:
        s = (-c * z + math.sqrt(c * c * z * z + 4.0 * line)) / 2.0
        return s * s
    # Count-model bisection on mu: survival at floor(line) equals p_over.
    from edge.lines import _count_survival   # NB when c>1, Poisson when c==1
    lo, hi = 0.0, 1.0
    while _count_survival(int(math.floor(line)), hi, c) < p_over:
        hi *= 2.0
        if hi > 1e6:
            return None
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if _count_survival(int(math.floor(line)), mid, c) < p_over:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _c_hat(rows, c):
    ratios = []
    for r in rows:
        mu = _mu_from_price(r["line"], r["p_over"], c)
        if mu is None or mu <= 0:
            continue
        ratios.append((r["actual"] - mu) ** 2 / mu)
    return math.sqrt(sum(ratios) / len(ratios)) if ratios else None


def fit_dispersion(graded, prop_type, c0=None):
    rows = [r for r in graded if r["prop_type"] == prop_type
            and P_BAND[0] <= r["p_over"] <= P_BAND[1]]
    if len(rows) < MIN_FIT:
        return None
    c = c0 or DISPERSION.get(prop_type, DEFAULT_DISPERSION)
    iterations = 0
    for iterations in range(1, 21):
        nxt = _c_hat(rows, c)
        if nxt is None:
            return None
        if abs(nxt - c) < 1e-3:
            c = nxt
            break
        c = nxt
    rng = random.Random(20260711)   # fixed seed: reports must be reproducible
    boots = []
    for _ in range(1000):
        sample = [rows[rng.randrange(len(rows))] for _ in rows]
        b = _c_hat(sample, c)
        if b is not None:
            boots.append(b)
    boots.sort()
    out = {"c": round(c, 3), "n": len(rows), "iterations": iterations,
           "ci90": (round(boots[len(boots) // 20], 3),
                    round(boots[len(boots) - 1 - len(boots) // 20], 3))}
    if len(rows) < MIN_TRUSTED:
        out["provisional"] = True
    return out


def fit_all(graded):
    out = {}
    for prop in sorted({r["prop_type"] for r in graded}):
        fit = fit_dispersion(graded, prop)
        if fit is not None:
            out[prop] = fit
    return out
```

Note the import of `_count_survival(k, mu, c)` — `edge/lines.py` gained `_neg_binomial`/`_poisson` internals in PR #48; if they are not already unified behind one `(k, mu, c)` survival function, add that thin wrapper **in lines.py** with a two-line test in `tests/test_lines.py` asserting it matches the Poisson path at c=1. That is the only permitted `lines.py` edit in this plan.

- [ ] **Step 4: Run tests to verify they pass**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py tests/test_lines.py -q`
Expected: all pass (synthetic-recovery test may take ~2s from the bootstrap — acceptable)

- [ ] **Step 5: Commit**

```bash
git add edge/calib.py tests/test_calib.py edge/lines.py tests/test_lines.py
git commit -m "feat(calib): variance-ratio dispersion estimator with bootstrap CI"
```

---

### Task 5: Cross-line validation + report renderer

**Files:**
- Modify: `edge/calib.py` (append)
- Test: `tests/test_calib.py` (append)

**Interfaces:**
- Consumes: `graded` rows; `translate_p_over` from `edge/lines.py`; `fit_all` results.
- Produces: `cross_line_log_loss(graded, dispersion) -> {prop_type: {"n": int, "log_loss": float}}` and `render_report(fits, val_old, val_new, misses, window) -> str` (markdown). The workflow (Task 6) writes that string to `docs/calibration/dispersion-<date>.md`.

**Why cross-line validation:** fitting c on the same rows that judge it would be circular. Instead, for every (date, league, player, prop) with **two or more** distinct closing lines, translate the price from line A to line B with `translate_p_over` under a candidate dispersion table and score the predicted P(X > B) against the realized indicator — exactly the operation the feature performs in production, with no DFS involvement. Lower log-loss under the fitted table than the prior table = the calibration genuinely helps.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_calib.py`)

```python
from edge.calib import cross_line_log_loss, render_report


def test_cross_line_log_loss_scores_translated_pairs():
    # Same player+prop at two lines on one date -> one A->B translation scored
    # against the realized indicator at B.
    graded = [
        {"date": "2026-07-11", "league": "wnba", "player": "a", "prop_type": "Points",
         "line": 16.5, "p_over": 0.50, "actual": 20.0},
        {"date": "2026-07-11", "league": "wnba", "player": "a", "prop_type": "Points",
         "line": 19.5, "p_over": 0.31, "actual": 20.0},
    ]
    out = cross_line_log_loss(graded, {"Points": 1.35})
    assert out["Points"]["n"] == 2            # A->B and B->A both scored
    assert 0.0 < out["Points"]["log_loss"] < 5.0


def test_cross_line_log_loss_skips_singletons():
    graded = [{"date": "2026-07-11", "league": "wnba", "player": "a",
               "prop_type": "Points", "line": 16.5, "p_over": 0.50, "actual": 20.0}]
    assert cross_line_log_loss(graded, {"Points": 1.35}) == {}


def test_render_report_contains_paste_ready_dict_and_gates():
    fits = {"Points": {"c": 1.21, "n": 400, "ci90": (1.1, 1.33), "iterations": 3},
            "Rebounds": {"c": 1.05, "n": 80, "ci90": (0.9, 1.2),
                         "iterations": 2, "provisional": True}}
    md = render_report(fits, {"Points": {"n": 50, "log_loss": 0.61}},
                       {"Points": {"n": 50, "log_loss": 0.58}},
                       {"player_missing": 3}, ("2026-07-01", "2026-07-14"))
    assert '"Points": 1.21,' in md            # paste-ready DISPERSION line
    assert "provisional" in md.lower()        # gated values clearly marked
    assert "0.58" in md and "0.61" in md      # old-vs-new validation visible
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the implementation** (append to `edge/calib.py`)

```python
from edge.lines import translate_p_over


def cross_line_log_loss(graded, dispersion):
    """Score A->B translations against realized indicators, per prop type. The
    dispersion table is swapped in by monkeypatching lines.DISPERSION for the
    call — translate_p_over reads it at call time."""
    import edge.lines as lines_mod
    by_group = {}
    for r in graded:
        by_group.setdefault(
            (r["date"], r["league"], str(r["player"]).lower(), r["prop_type"]),
            []).append(r)
    out = {}
    saved = lines_mod.DISPERSION
    lines_mod.DISPERSION = dispersion
    try:
        for (_, _, _, prop), rows in by_group.items():
            if len({r["line"] for r in rows}) < 2:
                continue
            for target in rows:
                points = [(r["line"], r["p_over"]) for r in rows
                          if r["line"] != target["line"]]
                got = translate_p_over(points, target["line"], prop_type=prop)
                if got is None:
                    continue
                p, _method = got
                p = min(max(p, 1e-6), 1.0 - 1e-6)
                hit = 1.0 if target["actual"] > target["line"] else 0.0
                ll = -(hit * math.log(p) + (1.0 - hit) * math.log(1.0 - p))
                agg = out.setdefault(prop, {"n": 0, "log_loss": 0.0})
                agg["n"] += 1
                agg["log_loss"] += ll
    finally:
        lines_mod.DISPERSION = saved
    for prop, agg in out.items():
        agg["log_loss"] = round(agg["log_loss"] / agg["n"], 4)
    return out


def render_report(fits, val_old, val_new, misses, window):
    lines = [f"# Dispersion calibration — {window[0]} .. {window[1]}", "",
             "| prop | fitted c | 90% CI | n | status |", "|---|---|---|---|---|"]
    for prop, f in sorted(fits.items()):
        status = "PROVISIONAL (n < 150)" if f.get("provisional") else "trusted"
        lines.append(f"| {prop} | {f['c']} | {f['ci90'][0]}–{f['ci90'][1]} "
                     f"| {f['n']} | {status} |")
    lines += ["", "## Cross-line validation (mean log-loss, lower is better)", "",
              "| prop | prior c | fitted c | n |", "|---|---|---|---|"]
    for prop in sorted(set(val_old) | set(val_new)):
        o, nw = val_old.get(prop), val_new.get(prop)
        lines.append(f"| {prop} | {o['log_loss'] if o else '—'} "
                     f"| {nw['log_loss'] if nw else '—'} | {nw['n'] if nw else 0} |")
    lines += ["", "## Paste-ready DISPERSION (trusted rows only)", "", "```python",
              "DISPERSION = {"]
    for prop, f in sorted(fits.items()):
        if not f.get("provisional"):
            lines.append(f'    "{prop}": {f["c"]},')
    lines += ["}", "```", "", f"Join misses: {misses}", ""]
    return "\n".join(lines)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib.py -q`
Expected: all pass

- [ ] **Step 5: Commit**

```bash
git add edge/calib.py tests/test_calib.py
git commit -m "feat(calib): cross-line validation and calibration report"
```

---

### Task 6: CLI runner + weekly workflow

**Files:**
- Create: `edge/calib_run_cli.py`
- Create: `.github/workflows/calibrate-dispersion.yml`
- Test: `tests/test_calib_run_cli.py`

**Interfaces:**
- Consumes: everything above, plus the Blob-listing helper `edge/clv_run_cli.py::list_snapshot_paths` (read it first — reuse its listing/auth approach against the `ev/archive/` prefix rather than reimplementing; generalize its prefix parameter if needed, keeping its own tests green) and `edge/backtest_run_cli.py::day_stats` for MLB.
- Produces: `python -m edge.calib_run_cli --days 30` → writes `docs/calibration/dispersion-<today>.md` and `docs/calibration/dispersion-<today>.json`, prints a one-line summary, exit 0 even when every prop gates (an empty report is honest, not an error). Exit nonzero only on infrastructure failure (Blob unreachable).

- [ ] **Step 1: Write the failing tests** — monkeypatch module-level fetch names (the repo's established runner-test pattern; see `tests/test_ev_run_local.py` for the style):

```python
# tests/test_calib_run_cli.py
"""Calibration CLI: archives + box scores in, report out. All fetchers are
module attributes monkeypatched here — no network in tests."""
import json

import edge.calib_run_cli as cli


def test_run_writes_report_and_json(tmp_path, monkeypatch):
    board = {"schema_version": 2, "props": [
        {"player": f"P{i}", "prop_type": "Points", "line": 16.5, "consensus_p": 0.5,
         "line_match": True, "league": "wnba", "books": ["fanduel"], "side": "over"}
        for i in range(60)]}
    monkeypatch.setattr(cli, "list_archive_paths",
                        lambda days: ["ev/archive/2026-07-11T23-00-00-000Z.json"])
    monkeypatch.setattr(cli, "fetch_board", lambda path: board)
    monkeypatch.setattr(cli, "stats_for",
                        lambda league, date: {f"p{i}": {"points": 17, "rebounds": 5,
                                                        "assists": 3, "threes": 1}
                                              for i in range(60)})
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)
    cli.main(["--days", "7"])
    md = list(tmp_path.glob("dispersion-*.md"))
    js = list(tmp_path.glob("dispersion-*.json"))
    assert len(md) == 1 and len(js) == 1
    data = json.loads(js[0].read_text(encoding="utf-8"))
    assert "Points" in data["fits"]


def test_run_survives_a_dead_stats_source(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "list_archive_paths",
                        lambda days: ["ev/archive/2026-07-11T23-00-00-000Z.json"])
    monkeypatch.setattr(cli, "fetch_board", lambda path: {"props": []})
    def boom(league, date):
        raise RuntimeError("wnba cdn down")
    monkeypatch.setattr(cli, "stats_for", boom)
    monkeypatch.setattr(cli, "OUT_DIR", tmp_path)
    cli.main(["--days", "7"])   # must not raise
    assert "0 graded" in capsys.readouterr().out
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/test_calib_run_cli.py -q`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write the CLI.** Thin main: list archive paths for the window → fetch + `closing_consensus` → per (league, date) `stats_for` (MLB = `backtest_run_cli.day_stats`; WNBA = `wnba_day_stats`; each date fail-soft with a printed reason) → `grade_observations` → `fit_all` → `cross_line_log_loss` twice (current `lines.DISPERSION` vs fitted values merged over it) → `render_report` → write md + json to `OUT_DIR` (default `Path("docs/calibration")`). Module-level names `list_archive_paths`, `fetch_board`, `stats_for`, `OUT_DIR` so the tests above patch them. Print `calib: {n_graded} graded, {len(fits)} fits, report -> {path}`.

- [ ] **Step 4: Write the workflow**, mirroring `backtest.yml`'s commit-the-report pattern (checkout, setup-python 3.12, `pip install -r requirements.txt`, run CLI with `BLOB_READ_WRITE_TOKEN` secret, `git add docs/calibration && git commit && git push` guarded by "nothing to commit" check; `permissions: contents: write`):

```yaml
name: calibrate-dispersion

# Fit the per-prop dispersion priors in edge/lines.py from archived closing
# consensus vs realized box scores, and COMMIT the report to docs/calibration/.
# The DISPERSION dict itself is updated by hand from the report (separate PR) —
# a constants change that moves real bets stays human-reviewed.
# NOTE: if Task-3 recon found the WNBA stats host datacenter-blocked, WNBA rows
# will show as player_missing here and calibrate only from local runs — the
# report says which; that is expected, not a failure.

on:
  schedule:
    - cron: "0 13 * * 1"   # Mondays ~9am ET, after the weekend slates settle
  workflow_dispatch: {}

permissions:
  contents: write

concurrency:
  group: edge-calibrate-dispersion
  cancel-in-progress: false

jobs:
  calibrate:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - name: Fit dispersion priors
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: python -m edge.calib_run_cli --days 30
      - name: Commit report
        run: |
          git config user.name "edge-bot"
          git config user.email "actions@github.com"
          git add docs/calibration
          git diff --cached --quiet || git commit -m "chore(calib): dispersion report"
          git push
```

- [ ] **Step 5: Run the full suites**

Run: `"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m pytest tests/ -q`
Expected: all pass (344 + the new files)

- [ ] **Step 6: Commit, then run the CLI once for real (local)**

```bash
git add edge/calib_run_cli.py tests/test_calib_run_cli.py .github/workflows/calibrate-dispersion.yml
git commit -m "feat(calib): calibration CLI + weekly report workflow"
"C:/Users/Alex/AppData/Local/Python/pythoncore-3.14-64/python.exe" -m edge.calib_run_cli --days 30
```

Expected on 2026-07-11: MLB props report real (provisional) fits from the ~3 days of archives; WNBA everything gates on n < 50. That is the correct honest output — the report exists, the numbers accrue weekly.

---

### Task 7: Ship + the follow-up that actually changes behavior

- [ ] **Step 1:** Branch was `feat/dispersion-calibration` throughout; push, open PR titled "Dispersion calibration: fit line-gap priors from realized outcomes", body summarizing the estimator + validation design; merge per standing preference.
- [ ] **Step 2:** Trigger `calibrate-dispersion.yml` once via `workflow_dispatch`; confirm it commits a report.
- [ ] **Step 3 (deferred, calendar):** after ~2 weeks of WNBA archives (around 2026-07-25), read the latest report. For every **trusted** row where the fitted c's 90% CI excludes the current prior AND cross-line log-loss improves, update `DISPERSION` in `edge/lines.py` in a small PR that cites the report file. Add any newly-trusted prop types missing from the dict (`Rebounds`, `Assists`, `3-Pointers Made`, and the WNBA combos currently falling to `DEFAULT_DISPERSION = 1.0` — almost certainly undersized for combos). Update the module docstring's "CONSERVATIVE PRIORS awaiting calibration" note to name the report as provenance.

---

## Self-Review

**Spec coverage:** capture (already exists — verified, documented), extraction (Task 1), grading MLB (Task 2), grading WNBA incl. recon risk + explicit stop rule (Task 3), estimator with gates + CIs (Task 4), non-circular validation + report (Task 5), automation + real run (Task 6), the behavior-changing follow-up with decision criteria (Task 7). Tennis explicitly out with reason.

**Placeholder scan:** Task 3's parser is honestly labeled recon-gated with a reference implementation and a stop rule — that is a contingency, not a placeholder. Task 4 names one conditional `lines.py` wrapper with its own test. No TBDs.

**Type consistency:** `graded` rows carry `date/league/player/prop_type/line/p_over/actual` end-to-end; `fit_all` → `{prop: {c, n, ci90, iterations, provisional?}}` consumed verbatim by `render_report`; CLI patch points named identically in test and step. ✓
