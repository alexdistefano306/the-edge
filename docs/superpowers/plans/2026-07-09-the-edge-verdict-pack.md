# The Edge — Verdict Pack Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Three small builds that speed up the verdict and protect it: (A) retro-backtest the model's archived closing leans against real box scores — hundreds of decided data points today; (B) a 5 pm Discord digest so the system taps the operator on the shoulder; (C) pre-registered decision rules + a visible stake-risk line.

**Architecture:** House patterns throughout: pure fixture-tested modules (`edge/backtest.py`, `edge/digest.py`, one boxscore parser in `mlb.py`), thin CLIs, own workflows. The backtest runs in CI via `workflow_dispatch` (Blob token + clean TLS live there) and commits its report artifact back to the repo. The digest is opt-in via a Discord webhook secret. The risk line rides the existing StatusBar data.

**Tech Stack:** Python 3.12 / pytest / requests · MLB StatsAPI schedules + boxscores · Vercel Blob listing (CLV job's pattern) · Discord webhook · GitHub Actions (`contents: write` for the artifact commit) · TypeScript / Vitest for the StatusBar line.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-09-the-edge-verdict-pack-design.md`.
- Join convention everywhere: lowercased player-name keys (`edge.clv.pick_key`); **no player-id resolution in the backtest** — day stats are name-keyed maps from full boxscores.
- Backtest covers prop types `Strikeouts`, `Hits`, `Total Bases` (stat keys per `edge/board.py PROP_STAT_KEY`); snapshot rows with null `prob_over` are skipped; pushes excluded from hit rates; neutral `"lean"` rows graded for calibration buckets but excluded from lean-accuracy.
- The backtest READS history; it changes no model code. Reading the report is a separate session after this plan ships.
- Digest is opt-in: no `DISCORD_WEBHOOK_URL` secret → the CLI prints "no webhook configured" and exits 0.
- Honest-reporting rule: name-match misses, skipped rows, and per-bucket sample sizes appear IN the artifact — never silently dropped.
- Tests before PRs: `python -m pytest tests/ -q`; dashboard tasks add `cd dashboard` + `npx vitest run` + `npx tsc --noEmit` (+ `npx next build` before the deploy).
- Conventional commits, no `Co-Authored-By`. PR-1 = Tasks 1–4 (branch `feat/model-backtest`), PR-2 = Tasks 5–6 (branch `feat/nightly-digest`), PR-3 = Task 7 (branch `feat/decision-rules`), Task 8 = verify/deploy/read.
- Deploys need explicit user OK. The Discord webhook creation is the user's 2-minute manual step (Task 6).

---

### Task 1: Name-keyed boxscore stats parser

**Files:**
- Modify: `edge/data/mlb.py` (append)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `parse_boxscore_stats(boxscore_json) -> dict[str, dict]` — `{lowercased full name: {"strikeOuts": int, "hits": int, "totalBases": int}}`, both teams merged; **pitcher strikeOuts from the pitching line, hitter stats from the batting line** (a pitcher's own batting Ks must not leak into his K-prop grade). Plain `/game/{pk}/boxscore` payloads (`fetch_boxscore` already exists) share the `teams.{side}.players.IDxxx.{person,stats}` nesting with GUMBO's boxscore.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/model-backtest
```

Append to `tests/data/test_mlb.py`:

```python
from edge.data.mlb import parse_boxscore_stats

BOX = {"teams": {
    "away": {"players": {"ID1": {"person": {"fullName": "Kevin Gausman"},
                                 "stats": {"pitching": {"strikeOuts": 8, "numberOfPitches": 95},
                                           "batting": {"strikeOuts": 2, "hits": 0, "totalBases": 0}}}}},
    "home": {"players": {"ID2": {"person": {"fullName": "Riley Greene"},
                                 "stats": {"batting": {"hits": 3, "totalBases": 7}}}}},
}}


def test_parse_boxscore_stats_name_keyed_pitching_beats_batting_for_ks():
    s = parse_boxscore_stats(BOX)
    assert s["kevin gausman"]["strikeOuts"] == 8      # pitching line, not his batting Ks
    assert s["riley greene"] == {"strikeOuts": 0, "hits": 3, "totalBases": 7}


def test_parse_boxscore_stats_tolerates_empty():
    assert parse_boxscore_stats({}) == {}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q` — FAIL (import).

- [ ] **Step 3: Implement** (append to `edge/data/mlb.py`)

```python
def parse_boxscore_stats(boxscore_json):
    """Full boxscore -> {lowercased player name: counting stats}, both teams.
    Pitcher strikeOuts come from the PITCHING line (a pitcher's batting Ks must
    not grade his K prop); hitter stats from the batting line. Name-keyed — the
    backtest joins on names, the system-wide convention."""
    out = {}
    for side in (boxscore_json.get("teams") or {}).values():
        for entry in (side.get("players") or {}).values():
            name = str(((entry.get("person") or {}).get("fullName")) or "").lower().strip()
            if not name:
                continue
            st = entry.get("stats") or {}
            pitching, batting = st.get("pitching") or {}, st.get("batting") or {}
            out[name] = {
                "strikeOuts": pitching.get("strikeOuts", batting.get("strikeOuts", 0)),
                "hits": batting.get("hits", 0),
                "totalBases": batting.get("totalBases", 0),
            }
    return out
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(backtest): name-keyed boxscore stats parser (pitching line wins for Ks)"
```

---

### Task 2: Pure backtest core — `edge/backtest.py`

**Files:**
- Create: `edge/backtest.py`
- Test: `tests/test_backtest.py`

**Interfaces:**
- Consumes: `edge.clv.stamp_to_et_date`, `edge.clv.pick_key`; snapshot dicts as archived by `scripts/publish-blob.mjs` (`{captured_at, props: [{player, prop_type, line, book, lean, prob_over}]}`).
- Produces:
  - `closing_by_date(path_snapshots: list[tuple[str, dict]]) -> dict[str, dict[str, dict]]` — `{et_date: {pick_key: {player, prop_type, line, prob_over, lean}}}`, last appearance per key per date wins (paths are lexicographically time-ordered; sort before calling).
  - `grade_row(row, day_stats) -> dict | None` — None when unmatchable (name miss, unknown prop type, null prob_over); else `{prob_over, lean, outcome}` where outcome ∈ `"over" | "under" | "push"` from actual value vs line.
  - `backtest_report(closing, stats_by_date) -> dict` — `{dates: {first, last, n}, sample, graded, pushes, name_misses, skipped, lean: {n, correct, accuracy, over: {n, accuracy}, under: {n, accuracy}}, buckets: [{lo, hi, n, over_rate}], by_prop_type: {type: {n, lean_accuracy}}}`. Buckets = 5-pt `prob_over` bins from 0.30 to 0.70 plus `<0.30` and `>=0.70` tails; `over_rate` = share of graded rows (pushes excluded) where outcome was `"over"`.
  - `format_report(rep) -> str` — the human table (mirrors `edge/calibrate.py`'s style).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_backtest.py`:

```python
from edge.backtest import closing_by_date, grade_row, backtest_report

SNAP_EARLY = {"captured_at": "e", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "lean": "OVER", "prob_over": 0.62},
]}
SNAP_LATE = {"captured_at": "l", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.5, "lean": "UNDER", "prob_over": 0.44},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "lean": "lean", "prob_over": 0.52},
    {"player": "Nobody Ever", "prop_type": "Hits", "line": 1.5, "lean": "OVER", "prob_over": 0.61},
    {"player": "No Prob", "prop_type": "Hits", "line": 1.5, "lean": None, "prob_over": None},
]}
PATHS = [("lines/2026-07-01T20-00-00-000Z.json", SNAP_EARLY),
         ("lines/2026-07-01T23-30-00-000Z.json", SNAP_LATE)]
DAY_STATS = {"2026-07-01": {
    "kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0},
    "riley greene": {"strikeOuts": 1, "hits": 2, "totalBases": 2},
}}


def test_closing_by_date_keeps_last_appearance():
    c = closing_by_date(PATHS)
    row = c["2026-07-01"]["kevin gausman|strikeouts"]
    assert row["line"] == 7.5 and row["lean"] == "UNDER"     # late snapshot wins


def test_grade_row_outcomes():
    c = closing_by_date(PATHS)["2026-07-01"]
    g = grade_row(c["kevin gausman|strikeouts"], DAY_STATS["2026-07-01"])
    assert g["outcome"] == "under"                            # 7 vs 7.5
    tb = grade_row(c["riley greene|total bases"], DAY_STATS["2026-07-01"])
    assert tb["outcome"] == "over"                            # 2 vs 1.5
    assert grade_row(c["nobody ever|hits"], DAY_STATS["2026-07-01"]) is None   # name miss
    assert grade_row(c["no prob|hits"], DAY_STATS["2026-07-01"]) is None       # null prob_over


def test_grade_row_push_on_integer_line():
    row = {"player": "Riley Greene", "prop_type": "Hits", "line": 2.0, "prob_over": 0.55, "lean": "OVER"}
    assert grade_row(row, DAY_STATS["2026-07-01"])["outcome"] == "push"        # 2 vs 2.0


def test_backtest_report_counts_and_calibration():
    rep = backtest_report(closing_by_date(PATHS), DAY_STATS)
    assert rep["sample"] == 4          # rows seen
    assert rep["graded"] == 2          # gausman + greene
    assert rep["name_misses"] == 1 and rep["skipped"] == 1
    # lean accuracy: UNDER lean, outcome under -> correct; neutral "lean" excluded
    assert rep["lean"] == {"n": 1, "correct": 1, "accuracy": 1.0,
                           "over": {"n": 0, "accuracy": 0.0},
                           "under": {"n": 1, "accuracy": 1.0}}
    # calibration: 0.44 falls in the 0.40-0.45 bucket with outcome "under" -> over_rate 0
    b = next(x for x in rep["buckets"] if x["lo"] == 0.40)
    assert b["n"] == 1 and b["over_rate"] == 0.0
    assert rep["dates"] == {"first": "2026-07-01", "last": "2026-07-01", "n": 1}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_backtest.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/backtest.py`**

```python
"""Retro-backtest of the MODEL's archived closing leans (grading is vs closing
snapshots, not pick-time — recorded as a caveat in the artifact). Reads history,
changes nothing: the point is a calibration verdict before live picks settle."""
from edge.clv import pick_key, stamp_to_et_date

STAT_KEY = {"Strikeouts": "strikeOuts", "Hits": "hits", "Total Bases": "totalBases"}


def closing_by_date(path_snapshots):
    """[(blob path, parsed snapshot)] -> {et_date: {key: closing row}}.
    Later paths overwrite earlier within a date (paths sort chronologically)."""
    out = {}
    for path, snap in sorted(path_snapshots, key=lambda t: t[0]):
        date = stamp_to_et_date(path)
        if not date:
            continue
        day = out.setdefault(date, {})
        for p in snap.get("props", []):
            if p.get("line") is None:
                continue
            day[pick_key(p["player"], p["prop_type"])] = {
                "player": p["player"], "prop_type": p["prop_type"],
                "line": float(p["line"]), "prob_over": p.get("prob_over"), "lean": p.get("lean"),
            }
    return out


def grade_row(row, day_stats):
    """A closing row + that date's name-keyed stats -> graded outcome, or None
    when unmatchable (no prob_over, unknown prop type, player not in any boxscore)."""
    if row.get("prob_over") is None:
        return None
    stat_key = STAT_KEY.get(row["prop_type"])
    if stat_key is None:
        return None
    stats = day_stats.get(str(row["player"]).lower().strip())
    if stats is None:
        return None
    value = stats.get(stat_key, 0)
    line = row["line"]
    outcome = "push" if value == line else ("over" if value > line else "under")
    return {"prob_over": row["prob_over"], "lean": row.get("lean"), "outcome": outcome}


def _bucket_edges():
    edges = [(0.0, 0.30)]
    lo = 0.30
    while lo < 0.70 - 1e-9:
        edges.append((round(lo, 2), round(lo + 0.05, 2)))
        lo += 0.05
    edges.append((0.70, 1.01))
    return edges


def backtest_report(closing, stats_by_date):
    sample = graded_rows = 0
    name_misses = skipped = pushes = 0
    grades = []
    dates = sorted(set(closing) & set(stats_by_date))
    for date in dates:
        day_stats = stats_by_date[date]
        for row in closing[date].values():
            sample += 1
            if row.get("prob_over") is None or STAT_KEY.get(row["prop_type"]) is None:
                skipped += 1
                continue
            g = grade_row(row, day_stats)
            if g is None:
                name_misses += 1
                continue
            graded_rows += 1
            if g["outcome"] == "push":
                pushes += 1
                continue
            grades.append(g)

    def acc(rows):
        n = len(rows)
        correct = sum(1 for g in rows
                      if str(g["lean"]).upper() == ("OVER" if g["outcome"] == "over" else "UNDER"))
        return {"n": n, "accuracy": (correct / n) if n else 0.0}, correct

    leaned = [g for g in grades if str(g["lean"]).upper() in ("OVER", "UNDER")]
    overall, correct = acc(leaned)
    over_side, _ = acc([g for g in leaned if str(g["lean"]).upper() == "OVER"])
    under_side, _ = acc([g for g in leaned if str(g["lean"]).upper() == "UNDER"])

    buckets = []
    for lo, hi in _bucket_edges():
        rows = [g for g in grades if lo <= g["prob_over"] < hi]
        buckets.append({"lo": lo, "hi": hi, "n": len(rows),
                        "over_rate": (sum(1 for g in rows if g["outcome"] == "over") / len(rows))
                        if rows else 0.0})

    by_prop = {}
    for prop in sorted({r["prop_type"] for day in closing.values() for r in day.values()}):
        prop_grades = []
        for date in dates:
            for row in closing[date].values():
                if row["prop_type"] != prop:
                    continue
                g = grade_row(row, stats_by_date[date])
                if g and g["outcome"] != "push" and str(g["lean"]).upper() in ("OVER", "UNDER"):
                    prop_grades.append(g)
        stats, _ = acc(prop_grades)
        if stats["n"]:
            by_prop[prop] = {"n": stats["n"], "lean_accuracy": stats["accuracy"]}

    return {
        "dates": {"first": dates[0] if dates else None, "last": dates[-1] if dates else None,
                  "n": len(dates)},
        "sample": sample, "graded": graded_rows, "pushes": pushes,
        "name_misses": name_misses, "skipped": skipped,
        "lean": {"n": overall["n"], "correct": correct, "accuracy": overall["accuracy"],
                 "over": over_side, "under": under_side},
        "buckets": buckets, "by_prop_type": by_prop,
    }


def format_report(rep):
    lines = [
        f"Backtest {rep['dates']['first']}..{rep['dates']['last']} ({rep['dates']['n']} slates)",
        f"Rows: {rep['sample']}  graded: {rep['graded']}  pushes: {rep['pushes']}  "
        f"name-misses: {rep['name_misses']}  skipped: {rep['skipped']}",
        f"Lean accuracy: {rep['lean']['accuracy']:.1%} ({rep['lean']['n']})  "
        f"OVER {rep['lean']['over']['accuracy']:.1%} ({rep['lean']['over']['n']})  "
        f"UNDER {rep['lean']['under']['accuracy']:.1%} ({rep['lean']['under']['n']})",
        "Calibration (P(over) bucket -> actual over rate):",
    ]
    for b in rep["buckets"]:
        if b["n"]:
            lines.append(f"  {b['lo']:.2f}-{b['hi']:.2f}: {b['over_rate']:.1%} ({b['n']})"
                         + ("  [small]" if b["n"] < 30 else ""))
    lines.append("By prop type:")
    for k, v in rep["by_prop_type"].items():
        lines.append(f"  {k}: {v['lean_accuracy']:.1%} ({v['n']})")
    return "\n".join(lines)
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_backtest.py -q` — ALL PASS.

```bash
git add edge/backtest.py tests/test_backtest.py
git commit -m "feat(backtest): pure core — closing rows, grading, calibration report"
```

---

### Task 3: Backtest CLI

**Files:**
- Create: `edge/backtest_run_cli.py`

**Interfaces:**
- Consumes: the Blob listing pattern from `edge/clv_run_cli.py` (`list_snapshot_paths(token)` returning `{pathname: public_url}` — import and reuse it directly), `fetch_schedule`/`fetch_boxscore` (mlb.py), `parse_boxscore_stats` (Task 1), Task 2's core. Env: `BLOB_READ_WRITE_TOKEN`.
- Produces: prints `format_report`; writes `docs/backtests/<today>-model-backtest.json` (full report + a `caveats` list) and `docs/backtests/<today>-model-backtest.md` (formatted report + caveats).

- [ ] **Step 1: Implement `edge/backtest_run_cli.py`**

```python
"""CLI: retro-backtest the model's archived closing leans vs real box scores.

Run:  python -m edge.backtest_run_cli          (CI via backtest.yml; needs
BLOB_READ_WRITE_TOKEN + statsapi access)

Grades every archived slate date: downloads all lines/ snapshots, takes each
prop's closing state per date, fetches that date's final boxscores once, joins
by name, and writes the report artifact to docs/backtests/. Reads history —
changes nothing."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

from edge.backtest import closing_by_date, backtest_report, format_report
from edge.clv_run_cli import list_snapshot_paths
from edge.data.mlb import fetch_schedule, fetch_boxscore, parse_boxscore_stats

CAVEATS = [
    "Graded vs CLOSING snapshot lines, not pick-time lines.",
    "Props pulled early (scratches) grade only if the player appears in a final boxscore.",
    "Name-keyed join; name_misses in the report counts rows dropped by name variants.",
    "Buckets under n=30 are noise — read the [small] tags.",
]


def day_stats(date):
    """One name-keyed stats map per date, from every FINAL game's boxscore."""
    stats = {}
    for d in fetch_schedule(date).get("dates", []):
        for g in d.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") != "Final":
                continue
            try:
                stats.update(parse_boxscore_stats(fetch_boxscore(g["gamePk"])))
            except Exception as e:
                print(f"  boxscore {g.get('gamePk')} failed: {e}")
    return stats


def main():
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    by_path = list_snapshot_paths(token)
    print(f"{len(by_path)} archived snapshots")
    snaps = []
    for path in sorted(by_path):
        r = requests.get(by_path[path], timeout=60)
        r.raise_for_status()
        snaps.append((path, r.json()))
    closing = closing_by_date(snaps)
    print(f"{len(closing)} slate dates: {min(closing)}..{max(closing)}")

    stats_by_date = {}
    for date in sorted(closing):
        stats_by_date[date] = day_stats(date)
        print(f"  {date}: {len(stats_by_date[date])} players with final stats")

    rep = backtest_report(closing, stats_by_date)
    text = format_report(rep)
    print("\n" + text)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    outdir = Path("docs/backtests")
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / f"{today}-model-backtest.json").write_text(
        json.dumps({"caveats": CAVEATS, **rep}, indent=1), encoding="utf-8")
    (outdir / f"{today}-model-backtest.md").write_text(
        f"# Model backtest — {today}\n\n```\n{text}\n```\n\n## Caveats\n"
        + "\n".join(f"- {c}" for c in CAVEATS) + "\n", encoding="utf-8")
    print(f"\nwrote docs/backtests/{today}-model-backtest.[json|md]")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Sanity + commit**

Run: `python -m pytest tests/ -q` — clean (CLI untested by convention; verify import: `python -c "import edge.backtest_run_cli"`).

```bash
git add edge/backtest_run_cli.py
git commit -m "feat(backtest): CLI — archives + boxscores -> committed report artifact"
```

---

### Task 4: `backtest.yml` (manual, commits its artifact); open PR-1

**Files:**
- Create: `.github/workflows/backtest.yml`

- [ ] **Step 1: Create `.github/workflows/backtest.yml`**

```yaml
name: backtest

# Manual one-shot (rerunnable): grade the model's archived closing leans against
# real box scores and COMMIT the report to docs/backtests/. Runs in CI because the
# Blob token and a clean TLS path to statsapi live here.

on:
  workflow_dispatch: {}

permissions:
  contents: write

concurrency:
  group: edge-backtest
  cancel-in-progress: false

jobs:
  backtest:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@v5

      - name: Set up Python
        uses: actions/setup-python@v6
        with:
          python-version: "3.12"

      - name: Install Python deps
        run: pip install -r requirements.txt

      - name: Run the backtest
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: python -m edge.backtest_run_cli

      - name: Commit the report
        run: |
          git config user.name "edge-backtest"
          git config user.email "actions@github.com"
          git add docs/backtests/
          git diff --cached --quiet || git commit -m "docs(backtest): model backtest report"
          git push
```

- [ ] **Step 2: Commit + PR-1 + run it**

```bash
git add .github/workflows/backtest.yml
git commit -m "feat(backtest): manual workflow that commits the report artifact"
git push -u origin feat/model-backtest
gh pr create --title "feat: retro model backtest from the line archives" --body "Grades every archived closing lean vs real box scores (name-keyed, no id resolution): calibration by P(over) bucket, lean accuracy, per-prop breakdown. Artifact commits to docs/backtests/. Reads history, changes nothing — per docs/superpowers/specs/2026-07-09-the-edge-verdict-pack-design.md."
```

After user review + `gh pr merge --merge`:

```bash
gh workflow run backtest.yml
```

Wait ~3–5 min; `gh run list --workflow=backtest.yml --limit 1` → success. Then `git pull` and **paste the full `docs/backtests/<date>-model-backtest.md` report at this checkpoint** — reading it is the whole point. Sanity gates before trusting it: `graded ≥ 200`, `name_misses / sample < 15%` (higher means the name join needs a fix before the numbers mean anything — stop and report if so).

---

### Task 5: Digest — pure message builder (PR-2)

**Files:**
- Create: `edge/digest.py`
- Test: `tests/test_digest.py`

**Interfaces:**
- Consumes: board.json shape (`props[]` with `in_focus`, `player`, `prop_type`, `line`, `projection.lean`, `edge.best.edge`), ev_board.json shape (`props[]` with `line_match`, `market_edge`, `player`, `prop_type`, `side`, `dfs_platform`; `sources` health).
- Produces: `build_message(board, ev_board, dash_url) -> str` — ≤2000 chars (Discord cap), fail-soft: `board=None` → "no board published"; `ev_board=None` → EV section omitted.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/nightly-digest
```

Create `tests/test_digest.py`:

```python
from edge.digest import build_message

BOARD = {"generated_at": "2026-07-09T21:00:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "in_focus": True,
     "projection": {"lean": "OVER", "prob_over": 0.63}, "edge": {"best": {"edge": 0.081}}},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "in_focus": True,
     "projection": {"lean": "UNDER", "prob_over": 0.41}, "edge": {"best": {"edge": 0.042}}},
    {"player": "Bench Guy", "prop_type": "Hits", "line": 0.5, "in_focus": False,
     "projection": {"lean": "OVER", "prob_over": 0.55}, "edge": {"best": {"edge": 0.01}}},
]}
EV = {"sources": {"pinnacle": {"ok": True}, "fanduel": {"ok": True}, "dk": {"ok": False}},
      "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "side": "over",
     "dfs_platform": "Underdog", "market_edge": 0.052, "line_match": True},
    {"player": "Low Edge", "prop_type": "Hits", "line": 1.5, "side": "over",
     "dfs_platform": "Underdog", "market_edge": 0.012, "line_match": True},
]}


def test_message_has_focus_top_and_ev_section():
    msg = build_message(BOARD, EV, "https://dash.example")
    assert "2 in focus" in msg
    assert "Kevin Gausman Strikeouts OVER" in msg and "+8.1" in msg
    assert "Market EV" in msg and "+5.2" in msg
    assert "Low Edge" not in msg                      # below +3.0 threshold
    assert "https://dash.example" in msg
    assert len(msg) <= 2000


def test_missing_ev_omits_section_and_missing_board_degrades():
    msg = build_message(BOARD, None, "u")
    assert "Market EV" not in msg
    assert "no board published" in build_message(None, EV, "u").lower()


def test_truncates_to_discord_cap():
    big = {"generated_at": "t", "props": [dict(BOARD["props"][0], player=f"Player {i}",
           in_focus=True) for i in range(200)]}
    assert len(build_message(big, None, "u")) <= 2000
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_digest.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/digest.py`**

```python
"""Nightly digest message (pure). The system taps the operator on the shoulder at
5pm ET instead of waiting to be opened — adherence is the real survival risk."""
DISCORD_CAP = 2000
EV_MIN = 0.03


def _fmt_edge(e):
    return f"+{e * 100:.1f}" if e is not None else "—"


def build_message(board, ev_board, dash_url):
    if not board:
        return f"The Edge — no board published yet today. {dash_url}"
    focus = [p for p in board.get("props", []) if p.get("in_focus")]
    focus.sort(key=lambda p: ((p.get("edge") or {}).get("best") or {}).get("edge") or -9,
               reverse=True)
    lines = [f"**The Edge — tonight** · {len(focus)} in focus"]
    for p in focus[:3]:
        lean = (p.get("projection") or {}).get("lean", "?")
        best = ((p.get("edge") or {}).get("best") or {})
        lines.append(f"• {p['player']} {p['prop_type']} {lean} {p['line']} ({_fmt_edge(best.get('edge'))})")
    if ev_board:
        hot = [r for r in ev_board.get("props", [])
               if r.get("line_match") and (r.get("market_edge") or 0) >= EV_MIN]
        hot.sort(key=lambda r: r["market_edge"], reverse=True)
        if hot:
            lines.append(f"**Market EV** · {len(hot)} rows ≥ +3.0")
            for r in hot[:3]:
                lines.append(f"• {r['player']} {r['prop_type']} {r['side']} {r['line']} "
                             f"@{r['dfs_platform']} ({_fmt_edge(r['market_edge'])})")
        dead = [k for k, v in (ev_board.get("sources") or {}).items() if not v.get("ok")]
        if dead:
            lines.append(f"sources dark: {', '.join(sorted(dead))}")
    lines.append(dash_url)
    msg = "\n".join(lines)
    return msg[:DISCORD_CAP - 1] + "…" if len(msg) > DISCORD_CAP else msg
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_digest.py -q` — ALL PASS.

```bash
git add edge/digest.py tests/test_digest.py
git commit -m "feat(digest): pure nightly message builder (focus top-3 + hot EV rows)"
```

---

### Task 6: Digest CLI + `digest.yml`; open PR-2

**Files:**
- Create: `edge/digest_run_cli.py`
- Create: `.github/workflows/digest.yml`

- [ ] **Step 1: Implement `edge/digest_run_cli.py`**

```python
"""CLI: post the 5pm digest to Discord. Opt-in: no DISCORD_WEBHOOK_URL -> prints a
notice and exits 0 (the feature simply isn't configured). Board/EV fetches are
fail-soft — a missing artifact degrades the message, never crashes it."""
import os

import requests

from edge.digest import build_message

DASH_URL = "https://dashboard-beige-phi-85.vercel.app"


def _fetch_json(url):
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        print(f"fetch failed ({e}); degrading")
        return None


def main():
    webhook = os.environ.get("DISCORD_WEBHOOK_URL")
    if not webhook:
        print("no webhook configured — digest is opt-in, exiting cleanly")
        return
    board = _fetch_json(os.environ.get("BOARD_BLOB_URL"))
    ev = _fetch_json(os.environ.get("EV_BLOB_URL"))
    msg = build_message(board, ev, DASH_URL)
    r = requests.post(webhook, json={"content": msg}, timeout=30)
    r.raise_for_status()
    print(f"posted ({len(msg)} chars)")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Create `.github/workflows/digest.yml`**

```yaml
name: digest

# 5pm ET nudge: tonight's focus top-3 + hot Market EV rows, posted to Discord.
# Opt-in — without the DISCORD_WEBHOOK_URL secret this exits 0 doing nothing.

on:
  schedule:
    - cron: "0 21 * * *"   # ~5pm EDT
  workflow_dispatch: {}

concurrency:
  group: edge-digest
  cancel-in-progress: false

jobs:
  digest:
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - uses: actions/checkout@v5

      - name: Set up Python
        uses: actions/setup-python@v6
        with:
          python-version: "3.12"

      - name: Install Python deps
        run: pip install -r requirements.txt

      - name: Post the digest
        env:
          DISCORD_WEBHOOK_URL: ${{ secrets.DISCORD_WEBHOOK_URL }}
          BOARD_BLOB_URL: ${{ secrets.BOARD_BLOB_URL }}
          EV_BLOB_URL: ${{ secrets.EV_BLOB_URL }}
        run: python -m edge.digest_run_cli
```

- [ ] **Step 3: MANUAL (user, ~2 min) — create the webhook + secrets**

In Discord: any server you own → channel → Edit Channel → Integrations → Webhooks → New Webhook → copy URL. Then:

```bash
gh secret set DISCORD_WEBHOOK_URL     # paste the webhook URL at the prompt
gh secret set BOARD_BLOB_URL          # the board.json public Blob URL (same value as Vercel's BOARD_BLOB_URL env)
gh secret set EV_BLOB_URL             # the ev_board.json public Blob URL
```

(If the user skips this, everything still ships — the workflow no-ops until the secret exists.)

- [ ] **Step 4: Commit + PR-2 + test-fire**

Run: `python -m pytest tests/ -q` — clean.

```bash
git add edge/digest_run_cli.py .github/workflows/digest.yml
git commit -m "feat(digest): 5pm Discord digest workflow (opt-in via webhook secret)"
git push -u origin feat/nightly-digest
gh pr create --title "feat: nightly Discord digest" --body "5pm ET push: focus top-3 + Market EV rows >= +3.0 + source health + dashboard link. Opt-in via DISCORD_WEBHOOK_URL secret; degrades gracefully when artifacts are missing."
```

After user review + merge: `gh workflow run digest.yml`, confirm success, and the user confirms the message landed in Discord (or "no webhook configured" in the log if they skipped Step 3).

---

### Task 7: Decision rules + StatusBar risk line (PR-3)

**Files:**
- Modify: `docs/the-edge-runbook.md`
- Modify: `dashboard/components/StatusBar.tsx`

- [ ] **Step 1: Branch + runbook section**

```bash
git checkout main
git pull
git checkout -b feat/decision-rules
```

Add to `docs/the-edge-runbook.md` (after the nightly-loop section):

```markdown
## Decision rules (pre-registered 2026-07-09)

Written BEFORE real staking so results can't move the goalposts. Editable until the
first real slip settles; frozen after.

**Per-feed graduation** — a feed's stakes may scale only when ALL of:
≥50 settled slips · ROI > 0 · avg CLV > 0 (reasoning feed: picks CLV; EV feeds: retro
feed-CLV from archives).

**Per-feed kill** — a feed retires (no appeals, no "one more week") when:
≥100 settled slips AND ROI < −8%.

**Skill revision** — the Eval tab's 25-decided-picks banner, as built. Every revision
bumps Model Version so cohorts stay comparable.

**Staking** — nightly total across ALL feeds ≤ 5% of bankroll · single slip ≤ 1% ·
if a rolling week draws down ≥ 10% of bankroll: two nights off, no exceptions.
```

- [ ] **Step 2: StatusBar risk line**

In `dashboard/components/StatusBar.tsx` (read it first; it already fetches `/api/bets` and holds `bankroll` + `todayPl`): compute today's total staked beside the existing today-P/L computation —

```ts
          setTodayStaked(slips.filter((s) => s.date === today).reduce((a, s) => a + s.stake, 0));
```

with `const [todayStaked, setTodayStaked] = useState<number | null>(null);`, and render next to the bankroll/P-L group:

```tsx
        {bankroll != null && todayStaked != null && (
          <span className={todayStaked > bankroll * 0.05 ? "text-amber-400" : "text-muted"}
                title="pre-registered cap: nightly total ≤ 5% of bankroll (see runbook decision rules)">
            risk ${todayStaked.toFixed(0)}/${(bankroll * 0.05).toFixed(0)}
          </span>
        )}
```

- [ ] **Step 3: Check + commit + PR-3**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — clean.

```bash
git add docs/the-edge-runbook.md dashboard/components/StatusBar.tsx
git commit -m "feat(rules): pre-registered decision rules + status-bar risk line"
git push -u origin feat/decision-rules
gh pr create --title "feat: pre-registered decision rules + stake-risk display" --body "Graduation/kill/staking rules registered before the first real dollar (runbook); StatusBar shows risk \$staked/\$cap, amber over the 5% nightly cap. Display-only — the guardrail is the rule."
```

After user review: `gh pr merge --merge`.

---

### Task 8: Verify + deploy + the read-through (manual gates)

- [ ] **Step 1:** `git checkout main && git pull`; full suites green (`python -m pytest tests/ -q`; `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build`).
- [ ] **Step 2: MANUAL — deploy** (StatusBar changed): `cd dashboard && npx vercel --prod --yes` with explicit OK. Smoke: risk line renders; over-cap turns amber (set bankroll low locally to test).
- [ ] **Step 3: Confirm the two robots:** `gh run list --workflow=backtest.yml --limit 1` and `--workflow=digest.yml` both green; the backtest report exists in `docs/backtests/` and the digest landed (or is cleanly unconfigured).
- [ ] **Step 4: The payoff — schedule the read-through.** The backtest report is the first real evidence about the model. Bring `docs/backtests/<date>-model-backtest.md` to a session and ask three questions: is `prob_over` calibrated (bucket rates ≈ bucket labels)? · is lean accuracy above the ~52.4% breakeven-ish bar? · which prop type carries it? What that reading says determines the next build — nothing else does.

---

## Out of scope (per spec)

Automated stake blocking · Telegram/email transports · skill or EV-feed backtests · any model change (that's the read-through's job) · scheduling backtest.yml (it's a manual one-shot; rerun after more archive accumulates).
