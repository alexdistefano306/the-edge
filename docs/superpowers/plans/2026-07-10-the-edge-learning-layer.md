# The Edge — Learning Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship the learning loop both ways: (A) a Blob-published training dataset built from every archived signal, a dependency-free learned calibrator that corrects the backtest's measured miscalibration (over-bias, ≥0.55 overconfidence, Total Bases harm) behind a champion/challenger gate, applied to the board as `cal_p`; (B) three structured decision fields the skill logs, a nightly scorecard the skill reads at the top of every packet, and skill v3.3.

**Architecture:** House patterns end to end. Pure fixture-tested modules (`edge/dataset.py`, `edge/calibrator.py`, `edge/scorecard.py`), thin CLIs, workflows mirroring existing ones, Node Blob-publish scripts mirroring `scripts/publish-ev-blob.mjs`, Metadata-API field provisioning riding `clv_run_cli` like its predecessors. The dataset builder reuses the backtest machinery verbatim (`closing_by_date`, `parse_boxscore_stats`, `list_snapshot_paths`). Everything new is fail-soft: missing calibration/scorecard artifacts degrade features, never crash.

**Tech Stack:** Python 3.12 stdlib (`sqlite3`, `math`) — the calibrator is plain-Python logistic regression, NO numpy/sklearn · pytest · Node `@vercel/blob` publish scripts · GitHub Actions · TypeScript/Vitest for the export envelope.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-10-the-edge-learning-layer-design.md`. Backtest evidence: `docs/backtests/2026-07-10-model-backtest.md`.
- **The calibrator NEVER ships a losing model:** challenger publishes only if holdout log-loss beats BOTH raw `prob_over` AND the current champion (if one exists), each by ≥ 0.001. Otherwise the CLI prints the loss table and exits 0 WITHOUT publishing.
- Holdout = the most recent **3 distinct slate dates**; training = everything earlier. Pushes excluded everywhere. Deterministic training (fixed epochs/lr, zero randomness).
- Dataset/calibration/scorecard artifacts live on Blob (`ml/training.sqlite`, `ml/calibration.json`, `skill/scorecard.json`), never committed to the repo. Blob URLs for consumers come via env/secrets like `EV_BLOB_URL` before them.
- Fail-soft consumption: scan without calibration → `cal_p: null`, ranking falls back to raw; export without scorecard → `scorecard: null`. No crash paths.
- Scorecard honesty: every slice carries `n`; tag slices render only at `n ≥ 5`; below 10 decided picks total the scorecard reports `"insufficient sample — priors unchanged"` and no slices.
- Join/date conventions as everywhere: `edge.clv.pick_key`, `stamp_to_et_date`, ET dates.
- Tests before PRs: `python -m pytest tests/ -q`; dashboard tasks add `cd dashboard` + `npx vitest run` + `npx tsc --noEmit` (+ `npx next build` pre-deploy). Conventional commits, no `Co-Authored-By`.
- PR-1 = Tasks 1–3 (branch `feat/learning-dataset`), PR-2 = Tasks 4–6 (branch `feat/learning-calibrator`), PR-3 = Tasks 7–11 (branch `feat/skill-feedback`), Task 12 = verify + deploy gate (deploy needs explicit user OK) + user uploads skill v3.3.
- Model Version bumps to **v3.3 exactly once**, in the skill md (Task 11).

---

### Task 1: Snapshot feature capture (publish-blob.mjs)

**Files:**
- Modify: `scripts/publish-blob.mjs` (the snapshot `props` map)

**Interfaces:**
- Produces: every snapshot entry for a **projectable** prop additionally carries `mu` (number) and `features` — `{platoon_mult, expected_pa, park_factor, opp_pitcher_factor, opp_k_factor}` pulled from `p.inputs` with `?? null` each. Non-projectable entries unchanged. Downstream (Task 2) reads these as nullable.

- [ ] **Step 1: Branch**

```bash
git checkout main
git pull
git checkout -b feat/learning-dataset
```

- [ ] **Step 2: Edit the snapshot map in `scripts/publish-blob.mjs`**

Replace the `props: board.props.map((p) => ({ ... }))` object body with:

```javascript
  props: board.props.map((p) => ({
    id: p.id,
    player: p.player,
    prop_type: p.prop_type,
    line: p.line,
    book: p.book,
    lean: p.projection ? p.projection.lean : null,
    prob_over: p.projection ? p.projection.prob_over : null,
    // learning-layer feature capture: nullable model inputs for every rated prop,
    // so the training dataset isn't limited to focus props going forward.
    mu: p.projection ? (p.projection.mu ?? null) : null,
    features: p.projectable && p.inputs ? {
      platoon_mult: p.inputs.platoon_mult ?? null,
      expected_pa: p.inputs.expected_pa ?? null,
      park_factor: p.inputs.park_factor ?? null,
      opp_pitcher_factor: p.inputs.opp_pitcher_factor ?? null,
      opp_k_factor: p.inputs.opp_k_factor ?? null,
    } : null,
  })),
```

- [ ] **Step 3: Static sanity + commit** (script needs a token to run; verification is a syntax check now and the CI scan-log check in Task 3)

Run: `node --check scripts/publish-blob.mjs` — exits clean.

```bash
git add scripts/publish-blob.mjs
git commit -m "feat(dataset): snapshots capture mu + model inputs for every rated prop"
```

---

### Task 2: Dataset builder core — `edge/dataset.py`

**Files:**
- Create: `edge/dataset.py`
- Test: `tests/test_dataset.py`

**Interfaces:**
- Consumes: closing rows as built by `edge.backtest.closing_by_date` — **note** Task-2-of-verdict-pack's `closing_by_date` keeps only `{player, prop_type, line, prob_over, lean}`; this task EXTENDS it (backward-compatibly) to also carry `book`, `mu`, `features` when present on snapshot entries. Day stats via `parse_boxscore_stats` shape.
- Produces: `training_rows(closing, stats_by_date) -> list[dict]` — one dict per graded non-null-prob row: `{date, player_key, prop_type, book, line, prob_over, lean, mu, platoon_mult, expected_pa, park_factor, opp_pitcher_factor, opp_k_factor, actual_value, outcome}` (`outcome ∈ over|under|push`; feature keys None when uncaptured); `write_sqlite(rows, path)` creating table `training` with those columns (TEXT/REAL, outcome TEXT) idempotently (`DROP TABLE IF EXISTS` then create — rebuilds are canonical); `manifest(rows) -> {"rows", "first", "last", "with_features"}`.

- [ ] **Step 1: Extend `closing_by_date` (in `edge/backtest.py`) to carry the new nullable fields**

In the inner loop of `closing_by_date`, replace the stored dict with:

```python
            day[pick_key(p["player"], p["prop_type"])] = {
                "player": p["player"], "prop_type": p["prop_type"],
                "line": float(p["line"]), "prob_over": p.get("prob_over"), "lean": p.get("lean"),
                "book": p.get("book"), "mu": p.get("mu"), "features": p.get("features"),
            }
```

(Existing backtest tests keep passing — they assert subset keys.)

- [ ] **Step 2: Failing tests** — create `tests/test_dataset.py`:

```python
from edge.dataset import training_rows, write_sqlite, manifest
import sqlite3

CLOSING = {"2026-07-01": {
    "kevin gausman|strikeouts": {"player": "Kevin Gausman", "prop_type": "Strikeouts",
        "line": 6.5, "prob_over": 0.62, "lean": "OVER", "book": "Underdog", "mu": 6.9,
        "features": {"platoon_mult": None, "expected_pa": None, "park_factor": 0.98,
                     "opp_pitcher_factor": None, "opp_k_factor": 1.07}},
    "riley greene|total bases": {"player": "Riley Greene", "prop_type": "Total Bases",
        "line": 1.5, "prob_over": None, "lean": None, "book": "PrizePicks", "mu": None,
        "features": None},
    "nobody|hits": {"player": "Nobody", "prop_type": "Hits", "line": 1.5,
        "prob_over": 0.58, "lean": "OVER", "book": None, "mu": None, "features": None},
}}
STATS = {"2026-07-01": {"kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0},
                        "riley greene": {"strikeOuts": 0, "hits": 2, "totalBases": 3}}}


def test_training_rows_grades_and_flattens_features():
    rows = training_rows(CLOSING, STATS)
    assert len(rows) == 1                       # null-prob skipped; name-miss skipped
    r = rows[0]
    assert r["date"] == "2026-07-01" and r["player_key"] == "kevin gausman|strikeouts"
    assert r["outcome"] == "over" and r["actual_value"] == 7
    assert r["park_factor"] == 0.98 and r["opp_k_factor"] == 1.07
    assert r["platoon_mult"] is None and r["mu"] == 6.9 and r["book"] == "Underdog"


def test_write_sqlite_round_trip_and_idempotent():
    rows = training_rows(CLOSING, STATS)
    write_sqlite(rows, ":memory:") ; # smoke: no error
    import tempfile, os
    path = os.path.join(tempfile.mkdtemp(), "t.sqlite")
    write_sqlite(rows, path)
    write_sqlite(rows, path)                    # rebuild, not append
    conn = sqlite3.connect(path)
    assert conn.execute("SELECT COUNT(*) FROM training").fetchone()[0] == 1
    got = conn.execute("SELECT prop_type, outcome, prob_over FROM training").fetchone()
    assert got == ("Strikeouts", "over", 0.62)


def test_manifest():
    m = manifest(training_rows(CLOSING, STATS))
    assert m == {"rows": 1, "first": "2026-07-01", "last": "2026-07-01", "with_features": 1}
```

- [ ] **Step 3: Run to verify failure** — `python -m pytest tests/test_dataset.py -q` → module missing.

- [ ] **Step 4: Implement `edge/dataset.py`**

```python
"""Training-dataset builder (pure): every archived closing row joined to its boxscore
label, features flattened, nullable where history predates capture. The Blob copy of
training.sqlite is canonical and rebuilt idempotently — the archives stay the source
of truth, this is just their learnable projection."""
import sqlite3

from edge.backtest import STAT_KEY, grade_row
from edge.clv import pick_key

FEATURE_KEYS = ["platoon_mult", "expected_pa", "park_factor",
                "opp_pitcher_factor", "opp_k_factor"]
COLUMNS = (["date", "player_key", "prop_type", "book", "line", "prob_over", "lean", "mu"]
           + FEATURE_KEYS + ["actual_value", "outcome"])


def training_rows(closing, stats_by_date):
    rows = []
    for date in sorted(set(closing) & set(stats_by_date)):
        day_stats = stats_by_date[date]
        for row in closing[date].values():
            g = grade_row(row, day_stats)
            if g is None:
                continue
            stats = day_stats[str(row["player"]).lower().strip()]
            feats = row.get("features") or {}
            rows.append({
                "date": date,
                "player_key": pick_key(row["player"], row["prop_type"]),
                "prop_type": row["prop_type"], "book": row.get("book"),
                "line": row["line"], "prob_over": row["prob_over"], "lean": row.get("lean"),
                "mu": row.get("mu"),
                **{k: feats.get(k) for k in FEATURE_KEYS},
                "actual_value": stats.get(STAT_KEY[row["prop_type"]], 0),
                "outcome": g["outcome"],
            })
    return rows


def write_sqlite(rows, path):
    conn = sqlite3.connect(path)
    try:
        conn.execute("DROP TABLE IF EXISTS training")
        cols = ", ".join(f"{c} TEXT" if c in ("date", "player_key", "prop_type", "book",
                                              "lean", "outcome") else f"{c} REAL"
                         for c in COLUMNS)
        conn.execute(f"CREATE TABLE training ({cols})")
        conn.executemany(
            f"INSERT INTO training VALUES ({', '.join('?' for _ in COLUMNS)})",
            [[r[c] for c in COLUMNS] for r in rows])
        conn.commit()
    finally:
        conn.close()


def manifest(rows):
    dates = sorted({r["date"] for r in rows})
    return {"rows": len(rows), "first": dates[0] if dates else None,
            "last": dates[-1] if dates else None,
            "with_features": sum(1 for r in rows
                                 if any(r[k] is not None for k in FEATURE_KEYS))}
```

- [ ] **Step 5: Run + commit** — `python -m pytest tests/test_dataset.py tests/test_backtest.py -q` then full suite; ALL PASS.

```bash
git add edge/backtest.py edge/dataset.py tests/test_dataset.py
git commit -m "feat(dataset): training rows from archives + boxscores; sqlite writer"
```

---

### Task 3: Dataset CLI + `dataset.yml`; open PR-1

**Files:**
- Create: `edge/dataset_run_cli.py`, `scripts/publish-ml-blob.mjs`, `.github/workflows/dataset.yml`

- [ ] **Step 1: `edge/dataset_run_cli.py`** (mirror of `backtest_run_cli` shape — snapshots + day stats already proven there)

```python
"""CLI: rebuild training.sqlite from the archives (canonical copy lives on Blob).

Run:  python -m edge.dataset_run_cli   (CI via dataset.yml; needs BLOB_READ_WRITE_TOKEN)"""
import json
import os

import requests

from edge.backtest import closing_by_date
from edge.backtest_run_cli import day_stats
from edge.clv_run_cli import list_snapshot_paths
from edge.dataset import training_rows, write_sqlite, manifest


def main():
    token = os.environ["BLOB_READ_WRITE_TOKEN"]
    by_path = list_snapshot_paths(token)
    snaps = []
    for path in sorted(by_path):
        try:
            r = requests.get(by_path[path], timeout=60)
            r.raise_for_status()
            snaps.append((path, r.json()))
        except Exception as e:
            print(f"  snapshot {path} failed: {e}")
    print(f"{len(snaps)}/{len(by_path)} snapshots downloaded")
    closing = closing_by_date(snaps)
    if not closing:
        print("0 slate dates — nothing to build")
        return
    stats_by_date = {d: day_stats(d) for d in sorted(closing)}
    rows = training_rows(closing, stats_by_date)
    write_sqlite(rows, "training.sqlite")
    print("manifest:", json.dumps(manifest(rows)))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: `scripts/publish-ml-blob.mjs`** (mirror publish-ev-blob; stable path only — rebuilds are canonical, no archive copies)

```javascript
// Publish training.sqlite (learning layer) to Vercel Blob at a stable path.
import { put } from "@vercel/blob";
import { readFileSync } from "node:fs";

const token = process.env.BLOB_READ_WRITE_TOKEN;
if (!token) { console.error("BLOB_READ_WRITE_TOKEN is not set"); process.exit(1); }

const blob = await put("ml/training.sqlite", readFileSync("training.sqlite"), {
  access: "public", contentType: "application/octet-stream",
  allowOverwrite: true, addRandomSuffix: false, token,
});
console.log("published ->", blob.url);
```

- [ ] **Step 3: `.github/workflows/dataset.yml`** (weekly + manual; shape mirrors ev.yml's python→node steps)

```yaml
name: dataset

# Learning layer: rebuild training.sqlite from the line archives + box scores and
# publish to Blob (ml/training.sqlite). Canonical copy is the Blob one; archives
# remain the source of truth, so this is idempotent and safe to rerun anytime.

on:
  schedule:
    - cron: "0 12 * * 1"   # Mondays ~8am ET
  workflow_dispatch: {}

concurrency:
  group: edge-dataset
  cancel-in-progress: false

jobs:
  dataset:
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
      - name: Build training.sqlite
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: python -m edge.dataset_run_cli
      - name: Set up Node (Blob publish)
        uses: actions/setup-node@v5
        with:
          node-version: "20"
      - name: Publish training.sqlite
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: |
          npm i @vercel/blob --no-save
          node scripts/publish-ml-blob.mjs
```

- [ ] **Step 4: Verify, commit, PR-1, prove live**

`python -m pytest tests/ -q` green; `python -c "import edge.dataset_run_cli"` clean; add `training.sqlite` to `.gitignore`.

```bash
git add edge/dataset_run_cli.py scripts/publish-ml-blob.mjs .github/workflows/dataset.yml .gitignore
git commit -m "feat(dataset): CLI + weekly workflow publishing ml/training.sqlite"
git push -u origin feat/learning-dataset
gh pr create --title "feat: learning-layer dataset — archives + labels -> ml/training.sqlite" --body "Per docs/superpowers/specs/2026-07-10-the-edge-learning-layer-design.md §A1–A2: snapshots capture mu+inputs for all rated props; dataset builder reuses the backtest join; Blob-published, idempotent."
gh pr merge --merge
gh workflow run dataset.yml
```

Poll to success; `gh run view --log | grep manifest:` — expect rows ≈ 7,400+ (matches backtest's graded count; `with_features` will be small/zero until tonight's scans capture features). Record the manifest line in the PR comment. **Also capture the printed Blob URL — Task 5's CLI and the calibrate workflow need it as the `ML_TRAINING_URL` secret:** `gh secret set ML_TRAINING_URL --body "<url>"`.

---

### Task 4: Calibrator core — `edge/calibrator.py` (the crown jewel; test hard)

**Files:**
- Create: `edge/calibrator.py`
- Test: `tests/test_calibrator.py`

**Interfaces:**
- Produces (all pure, deterministic, stdlib-only):
  - `featurize(row) -> list[float]` — `[logit(prob_over), is_hits, is_tb, is_ks, lean_over]` (prob clamped to [1e-4, 1−1e-4]; prop one-hots; lean_over = 1.0 iff lean upper()=="OVER").
  - `train(rows, lr=0.05, epochs=400) -> list[float]` — logistic-regression weights `[bias, *features]` by full-batch gradient descent on log-loss; label = `outcome == "over"`; rows with `outcome == "push"` or null `prob_over` are the CALLER's job to exclude.
  - `predict(weights, row) -> float` — sigmoid(bias + w·featurize(row)).
  - `log_loss(rows, prob_fn) -> float` — mean negative log-likelihood, probs clamped.
  - `split_holdout(rows, holdout_dates=3) -> (train_rows, holdout_rows)` — last N distinct dates by string sort are holdout.
  - `gate(train_rows, holdout_rows, champion_weights=None, min_gain=0.001) -> dict` — trains challenger; computes holdout losses for `raw` (prob_over as-is), `champion` (None-skipped), `challenger`; returns `{"ship": bool, "weights", "losses": {...}}` with ship=True iff challenger < raw − min_gain AND (champion is None or challenger < champion − min_gain).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main && git pull && git checkout -b feat/learning-calibrator
```

Create `tests/test_calibrator.py`:

```python
import math

from edge.calibrator import featurize, train, predict, log_loss, split_holdout, gate


def _row(p, prop="Hits", lean="OVER", outcome="over", date="2026-07-01"):
    return {"prob_over": p, "prop_type": prop, "lean": lean, "outcome": outcome, "date": date}


def test_featurize_shape_and_clamps():
    f = featurize(_row(0.62, prop="Total Bases", lean="UNDER"))
    assert len(f) == 5
    assert abs(f[0] - math.log(0.62 / 0.38)) < 1e-9
    assert f[1:] == [0.0, 1.0, 0.0, 0.0]          # is_hits, is_tb, is_ks, lean_over
    assert featurize(_row(1.0))[0] == featurize(_row(0.9999))[0]   # clamped


def test_train_learns_the_backtest_pathology():
    # Synthetic version of the measured problem: model says 0.65, reality is a coin flip.
    rows = [_row(0.65, outcome="over") for _ in range(60)] + \
           [_row(0.65, outcome="under") for _ in range(60)]
    w = train(rows)
    p = predict(w, _row(0.65))
    assert abs(p - 0.5) < 0.05                     # calibrated toward reality
    assert log_loss(rows, lambda r: predict(w, r)) < log_loss(rows, lambda r: r["prob_over"])


def test_train_preserves_real_signal():
    # When the raw prob IS informative, calibration must not destroy it.
    rows = ([_row(0.70, outcome="over") for _ in range(70)]
            + [_row(0.70, outcome="under") for _ in range(30)]
            + [_row(0.35, outcome="under", lean="UNDER") for _ in range(65)]
            + [_row(0.35, outcome="over", lean="UNDER") for _ in range(35)])
    w = train(rows)
    assert predict(w, _row(0.70)) > 0.6
    assert predict(w, _row(0.35, lean="UNDER")) < 0.45


def test_split_holdout_takes_last_dates():
    rows = [_row(0.6, date=d) for d in
            ("2026-07-01", "2026-07-02", "2026-07-03", "2026-07-04", "2026-07-05")]
    tr, ho = split_holdout(rows, holdout_dates=2)
    assert {r["date"] for r in ho} == {"2026-07-04", "2026-07-05"}
    assert {r["date"] for r in tr} == {"2026-07-01", "2026-07-02", "2026-07-03"}


def test_gate_ships_only_when_beating_raw():
    # Miscalibrated world -> challenger should beat raw and ship.
    biased = [_row(0.65, outcome=("over" if i % 2 else "under"), date=f"2026-07-{1 + i % 9:02d}")
              for i in range(180)]
    out = gate(*split_holdout(biased))
    assert out["ship"] is True
    assert out["losses"]["challenger"] < out["losses"]["raw"] - 0.001

    # Perfectly-calibrated world -> nothing to gain -> refuse to ship.
    import random
    rng = random.Random(7)
    fair = [_row(0.6, outcome=("over" if rng.random() < 0.6 else "under"),
                 date=f"2026-07-{1 + i % 9:02d}") for i in range(400)]
    out2 = gate(*split_holdout(fair))
    assert out2["ship"] is False


def test_gate_respects_champion():
    biased = [_row(0.65, outcome=("over" if i % 2 else "under"), date=f"2026-07-{1 + i % 9:02d}")
              for i in range(180)]
    tr, ho = split_holdout(biased)
    champ = gate(tr, ho)["weights"]
    again = gate(tr, ho, champion_weights=champ)   # identical challenger can't beat champ by margin
    assert again["ship"] is False
```

- [ ] **Step 2: Run to verify failure** — `python -m pytest tests/test_calibrator.py -q` → module missing.

- [ ] **Step 3: Implement `edge/calibrator.py`**

```python
"""Learned calibration (pure, stdlib-only): plain-Python logistic regression over
[logit(prob_over), prop one-hots, lean direction]. Exists because the backtest
measured structured miscalibration — global over-bias, tail overconfidence, and
per-prop differences — exactly the shape a logistic recalibration corrects.
Deterministic: fixed epochs/learning rate, zero randomness. The gate() NEVER ships
a model that fails to beat raw prob_over (and any sitting champion) on holdout."""
import math

EPS = 1e-4


def _clamp(p, lo=EPS, hi=1 - EPS):
    return min(max(p, lo), hi)


def _logit(p):
    p = _clamp(p)
    return math.log(p / (1 - p))


def _sigmoid(z):
    if z >= 0:
        return 1 / (1 + math.exp(-z))
    e = math.exp(z)
    return e / (1 + e)


def featurize(row):
    pt = row.get("prop_type")
    return [_logit(row["prob_over"]),
            1.0 if pt == "Hits" else 0.0,
            1.0 if pt == "Total Bases" else 0.0,
            1.0 if pt == "Strikeouts" else 0.0,
            1.0 if str(row.get("lean", "")).upper() == "OVER" else 0.0]


def predict(weights, row):
    x = featurize(row)
    return _sigmoid(weights[0] + sum(w * v for w, v in zip(weights[1:], x)))


def train(rows, lr=0.05, epochs=400):
    n_feat = 5
    w = [0.0] * (n_feat + 1)
    n = len(rows)
    if n == 0:
        return w
    feats = [featurize(r) for r in rows]
    labels = [1.0 if r["outcome"] == "over" else 0.0 for r in rows]
    for _ in range(epochs):
        g = [0.0] * (n_feat + 1)
        for x, y in zip(feats, labels):
            err = _sigmoid(w[0] + sum(wi * v for wi, v in zip(w[1:], x))) - y
            g[0] += err
            for i, v in enumerate(x):
                g[i + 1] += err * v
        for i in range(n_feat + 1):
            w[i] -= lr * g[i] / n
    return w


def log_loss(rows, prob_fn):
    total = 0.0
    for r in rows:
        p = _clamp(prob_fn(r))
        y = 1.0 if r["outcome"] == "over" else 0.0
        total += -(y * math.log(p) + (1 - y) * math.log(1 - p))
    return total / len(rows) if rows else 0.0


def split_holdout(rows, holdout_dates=3):
    dates = sorted({r["date"] for r in rows})
    hold = set(dates[-holdout_dates:]) if dates else set()
    return ([r for r in rows if r["date"] not in hold],
            [r for r in rows if r["date"] in hold])


def gate(train_rows, holdout_rows, champion_weights=None, min_gain=0.001):
    weights = train(train_rows)
    losses = {"raw": log_loss(holdout_rows, lambda r: r["prob_over"]),
              "challenger": log_loss(holdout_rows, lambda r: predict(weights, r))}
    if champion_weights is not None:
        losses["champion"] = log_loss(holdout_rows, lambda r: predict(champion_weights, r))
    ship = losses["challenger"] < losses["raw"] - min_gain and (
        champion_weights is None or losses["challenger"] < losses["champion"] - min_gain)
    return {"ship": ship, "weights": weights, "losses": losses}
```

- [ ] **Step 4: Run + commit** — `python -m pytest tests/test_calibrator.py -q` then full suite; ALL PASS.

```bash
git add edge/calibrator.py tests/test_calibrator.py
git commit -m "feat(calibrator): stdlib logistic recalibration with champion/challenger gate"
```

---

### Task 5: Calibrate CLI + workflow

**Files:**
- Create: `edge/calibrate_model_cli.py` (NOT `calibrate_run_cli` — `edge/calibrate.py` already exists for pick-calibration; keep names distinct), `scripts/publish-calibration-blob.mjs`, `.github/workflows/calibrate-model.yml`

**Interfaces:**
- Consumes: `ML_TRAINING_URL` env (Blob URL from Task 3), `BLOB_READ_WRITE_TOKEN`. Reads current champion from `ML_CALIBRATION_URL` env if set (fail-soft None).
- Produces: on ship=True writes `calibration.json` = `{"weights", "trained_at_rows", "holdout_losses", "feature_names"}` and the Node script publishes to `ml/calibration.json`; on ship=False prints the loss table and exits 0 WITHOUT writing/publishing (the workflow step guards on file existence).

- [ ] **Step 1: `edge/calibrate_model_cli.py`**

```python
"""CLI: train the calibrator on ml/training.sqlite and publish calibration.json —
ONLY if it beats raw prob_over (and the sitting champion) on held-out slates.

Run:  python -m edge.calibrate_model_cli   (CI via calibrate-model.yml)"""
import json
import os
import sqlite3
import tempfile

import requests

from edge.calibrator import split_holdout, gate
from edge.dataset import COLUMNS

FEATURE_NAMES = ["bias", "logit_p", "is_hits", "is_tb", "is_ks", "lean_over"]


def _fetch_champion():
    url = os.environ.get("ML_CALIBRATION_URL")
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        return r.json().get("weights")
    except Exception as e:
        print(f"no champion readable ({e}); gating vs raw only")
        return None


def main():
    url = os.environ["ML_TRAINING_URL"]
    r = requests.get(url, timeout=120)
    r.raise_for_status()
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as f:
        f.write(r.content)
        db_path = f.name
    conn = sqlite3.connect(db_path)
    rows = [dict(zip(COLUMNS, rec)) for rec in
            conn.execute(f"SELECT {', '.join(COLUMNS)} FROM training")]
    conn.close()
    rows = [x for x in rows if x["outcome"] in ("over", "under") and x["prob_over"] is not None]
    print(f"{len(rows)} usable rows")
    if len(rows) < 500:
        print("below 500-row floor — refusing to train")
        return
    out = gate(*split_holdout(rows), champion_weights=_fetch_champion())
    print("losses:", json.dumps({k: round(v, 5) for k, v in out["losses"].items()}))
    if not out["ship"]:
        print("GATE: challenger does not clear the bar — not publishing")
        return
    with open("calibration.json", "w", encoding="utf-8") as f:
        json.dump({"weights": out["weights"], "trained_at_rows": len(rows),
                   "holdout_losses": out["losses"], "feature_names": FEATURE_NAMES}, f)
    print("GATE: SHIP — calibration.json written")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: `scripts/publish-calibration-blob.mjs`** — copy `publish-ml-blob.mjs` verbatim with `training.sqlite`→`calibration.json`, path `ml/calibration.json`, contentType `application/json`.

- [ ] **Step 3: `.github/workflows/calibrate-model.yml`** — copy `dataset.yml`'s shape with: name `calibrate-model`; cron `0 13 * * 1` (after Monday's dataset build) + dispatch; run step `python -m edge.calibrate_model_cli` with env `ML_TRAINING_URL: ${{ secrets.ML_TRAINING_URL }}`, `ML_CALIBRATION_URL: ${{ secrets.ML_CALIBRATION_URL }}`, `BLOB_READ_WRITE_TOKEN`; publish step guarded:

```yaml
      - name: Publish calibration.json (only if the gate shipped)
        if: ${{ hashFiles('calibration.json') != '' }}
        env:
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: |
          npm i @vercel/blob --no-save
          node scripts/publish-calibration-blob.mjs
```

(Node setup step before it, unconditional, same as dataset.yml.)

- [ ] **Step 4: Verify + commit** — full pytest green; `python -c "import edge.calibrate_model_cli"` clean; `calibration.json` added to `.gitignore`.

```bash
git add edge/calibrate_model_cli.py scripts/publish-calibration-blob.mjs .github/workflows/calibrate-model.yml .gitignore
git commit -m "feat(calibrator): training CLI + gated weekly workflow publishing ml/calibration.json"
```

---

### Task 6: Scan applies `cal_p`; ranking switches; open PR-2

**Files:**
- Modify: `edge/scan.py` (fetch calibration fail-soft; inject `cal_p` into projections)
- Modify: `edge/board.py` (ranking uses `cal_p` when present)
- Modify: `.github/workflows/scan.yml` (env `ML_CALIBRATION_URL`)
- Modify: `dashboard/lib/types.ts` (`Projection.cal_p`)
- Test: `tests/test_board.py` (append), `tests/test_scan.py` (append)

**Interfaces:**
- scan: module-level `load_calibration()` fetching `ML_CALIBRATION_URL` (env; missing/fail → None) once per run; where the enricher builds `proj` (before `build_board`), each projectable projection gains `"cal_p": round(predict(weights, {...}), 4)` when weights exist else `None`. Inputs to predict: `prob_over`, `prop_type`, and lean derived the same way `_lean` does.
- board: in `build_board`, the ranking probability becomes `rank_p = proj.get("cal_p") if proj.get("cal_p") is not None else prob_over` — used for BOTH the clamped rank-edge computation and `prerank_score`; the DISPLAYED `edge_block` stays computed from raw `prob_over` (labeled honesty: raw remains the model's statement; cal_p is the ranking brain until v3.3 ships it as the anchor).
- types: `Projection` gains `cal_p: number | null`.

- [ ] **Step 1: Failing tests**

Append to `tests/test_board.py`:

```python
def test_ranking_prefers_cal_p_when_present():
    # raw prob says extreme (0.95) but cal_p says coin flip -> a modest cal_p prop outranks it
    def mk(player, prob, cal):
        return {"player": player, "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
                "platforms": ["PrizePicks"], "team": "DET",
                "_proj": {"mu": 1.0, "prob_over": prob, "cal_p": cal, "variance_class": "stable"}}
    def enrich(prop):
        return {"projection": dict(prop["_proj"]), "inputs": {}, "recent_form": None,
                "splits": None, "opponent_context": None, "conditions": None,
                "data_gaps": [], "matchup": None}
    entries = build_board([mk("A", 0.95, 0.51), mk("B", 0.62, 0.62)], enrich, top_n=1)
    by = {e["player"]: e for e in entries}
    assert by["B"]["rank"] == 1 and by["B"]["in_focus"]
    assert by["A"]["edge"]["my_p"] == 0.95          # displayed edge still raw
```

Append to `tests/test_scan.py`:

```python
def test_apply_calibration_injects_cal_p():
    from edge.scan import apply_calibration
    proj = {"mu": 6.2, "prob_over": 0.71, "variance_class": "stable"}
    weights = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]        # identity-ish: sigmoid(logit(p)) = p
    out = apply_calibration(proj, "Strikeouts", weights)
    assert abs(out["cal_p"] - 0.71) < 1e-3
    assert apply_calibration(dict(proj), "Strikeouts", None)["cal_p"] is None
```

- [ ] **Step 2: Verify failures**, then implement:

`edge/scan.py` — add near the packet helpers:

```python
def apply_calibration(proj, prop_type, weights):
    """Attach the learned calibrated probability (or None, fail-soft). Raw prob_over
    stays untouched — cal_p is the ranking brain, raw remains the model's statement."""
    if weights is None:
        proj["cal_p"] = None
        return proj
    from edge.calibrator import predict
    row = {"prob_over": proj["prob_over"], "prop_type": prop_type,
           "lean": _lean_for_cal(proj["prob_over"])}
    proj["cal_p"] = round(predict(weights, row), 4)
    return proj


def _lean_for_cal(prob_over):
    if prob_over >= 0.55:
        return "OVER"
    if prob_over <= 0.45:
        return "UNDER"
    return "lean"


def load_calibration():
    """ml/calibration.json weights, or None (missing env, fetch failure, bad shape)."""
    url = os.environ.get("ML_CALIBRATION_URL")
    if not url:
        return None
    try:
        r = requests.get(url, timeout=30)
        r.raise_for_status()
        w = r.json().get("weights")
        return w if isinstance(w, list) and len(w) == 6 else None
    except Exception as e:
        print(f"calibration unavailable ({e}); ranking on raw prob_over")
        return None
```

Wire: in the scan's main flow, `cal_weights = load_calibration()` once; in the enricher where `proj` is finalized (both pitcher and hitter branches converge on a `projection` dict), call `apply_calibration(proj, prop_type, cal_weights)`. (Read the file; there is a single point where `{"projection": proj, ...}` is returned — apply just before.)

`edge/board.py` — in `build_board`'s scoring block, insert after `prob_over = ...`:

```python
        cal_p = e["projection"].get("cal_p")
        rank_p = cal_p if cal_p is not None else prob_over
```

and use `rank_p` in place of `prob_over` for `prerank_score(...)` and the `clamped = ...` line (displayed `eb = edge_block(prop, prob_over)` unchanged).

`.github/workflows/scan.yml` — add to the scan step's `env:`: `ML_CALIBRATION_URL: ${{ secrets.ML_CALIBRATION_URL }}`.

`dashboard/lib/types.ts` — `Projection` gains `cal_p: number | null;` (and any test fixture literals gain `cal_p: null`).

- [ ] **Step 3: Full suites both stacks; commit; PR-2; prove live**

```bash
git add edge/scan.py edge/board.py .github/workflows/scan.yml dashboard/lib/types.ts tests/test_board.py tests/test_scan.py dashboard/__tests__
git commit -m "feat(calibrator): scan injects cal_p; focus ranking runs on calibrated probability"
git push -u origin feat/learning-calibrator
gh pr create --title "feat: learned calibration — gated training + cal_p ranking" --body "Per spec §A3: stdlib logistic recalibration, champion/challenger gate (never ships a loser), scan applies cal_p fail-soft, ranking switches to calibrated probability. Directly corrects the backtest's measured over-bias/tail overconfidence/TB harm."
gh pr merge --merge
gh workflow run calibrate-model.yml
```

Poll; read the log's loss table. EITHER outcome is a valid result: `GATE: SHIP` (then `gh secret set ML_CALIBRATION_URL --body "<published url>"` and `gh workflow run scan.yml`, confirm board props carry `cal_p`) or `GATE: challenger does not clear the bar` (record the loss table — raw was already calibrated enough; cal_p stays null everywhere, fail-soft holds). Record which in the PR comment.

---

### Task 7: Decision fields (PR-3)

**Files:**
- Modify: `edge/clv_fields.py` (add `DECISION_FIELDS` + `ensure_decision_fields`), `edge/clv_run_cli.py` (call it beside the existing ensures)
- Test: `tests/test_clv.py` (append)

**Interfaces:**
- `DECISION_FIELDS`: `Reveal Delta` (number, precision 2) · `Model Agreement` (singleSelect: `agrees`/`disagrees`/`no_model`) · `Data Gaps Hit` (singleLineText). `ensure_decision_fields(api_key, base_id, table_id, http=requests) -> list[str]` — identical idempotent pattern to `ensure_clv_fields` (reuse its schema-read; factor a private `_ensure(specs, ...)` helper both call so the logic isn't duplicated a third time).

- [ ] **Step 1: Branch + failing tests** (`git checkout main && git pull && git checkout -b feat/skill-feedback`). Append to `tests/test_clv.py`, reusing its FakeHttp/_Resp stubs:

```python
from edge.clv_fields import ensure_decision_fields


def test_decision_fields_created_when_missing():
    http = FakeHttp(existing_fields=["Player", "Reveal Delta"])
    created = ensure_decision_fields("k", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Model Agreement", "Data Gaps Hit"]
    ma = next(p for p in http.posted if p["name"] == "Model Agreement")
    assert [c["name"] for c in ma["options"]["choices"]] == ["agrees", "disagrees", "no_model"]


def test_decision_fields_noop_when_all_exist():
    http = FakeHttp(existing_fields=["Reveal Delta", "Model Agreement", "Data Gaps Hit"])
    assert ensure_decision_fields("k", "b", "tblOW46BXyD7XyNlF", http=http) == []
```

- [ ] **Step 2: Implement** (refactor `ensure_clv_fields` internals into `_ensure(api_key, base_id, table_id, specs, http)`; both public functions delegate; existing tests stay green):

```python
DECISION_FIELDS = [
    {"name": "Reveal Delta", "type": "number", "options": {"precision": 2}},
    {"name": "Model Agreement", "type": "singleSelect",
     "options": {"choices": [{"name": "agrees"}, {"name": "disagrees"}, {"name": "no_model"}]}},
    {"name": "Data Gaps Hit", "type": "singleLineText"},
]


def ensure_decision_fields(api_key, base_id, table_id, http=requests):
    return _ensure(api_key, base_id, table_id, DECISION_FIELDS, http)
```

In `edge/clv_run_cli.py` `main()`, beside the existing ensure calls:

```python
    created_dec = ensure_decision_fields(api_key, base, table_id)
    if created_dec:
        print(f"Provisioned Picks fields: {', '.join(created_dec)}")
```

- [ ] **Step 3: Full pytest green; commit** — `feat(skill): decision-data fields — reveal delta, model agreement, data gaps hit`.

---

### Task 8: Scorecard core — `edge/scorecard.py`

**Files:**
- Create: `edge/scorecard.py`
- Test: `tests/test_scorecard.py`

**Interfaces:**
- `build_scorecard(pick_rows, min_n=5, min_total=10) -> dict` — pick_rows are Airtable `{"fields": {...}}` records. Output: `{"generated_at": None, "decided", "hit_rate", "by_confidence": {...}, "by_edge_type": {...}, "by_key_factor": {...}, "by_prop_type": {...}, "by_model_agreement": {...}, "working": [...], "not_working": [...], "note": str|None}` — each slice `{n, hit_rate, avg_clv}` (avg_clv over rows carrying CLV; None if none), slices rendered only at `n ≥ min_n`; if decided < min_total → `{"decided": n, "note": "insufficient sample — priors unchanged"}` and no slices; `working`/`not_working` = top/bottom 2 Key Factors by avg_clv (n≥min_n, CLV present), formatted `"platoon (avg CLV +0.31, 7 picks)"`. `generated_at` injected by the caller.

- [ ] **Step 1: Failing tests** — create `tests/test_scorecard.py` (use verbatim):

```python
from edge.scorecard import build_scorecard


def _pick(result, conf, edge_type, factors, prop, agree, clv):
    return {"fields": {"Result": result, "Confidence %": conf, "Edge Type": edge_type,
                       "Key Factors": factors, "Prop Type": prop,
                       "Model Agreement": agree, "CLV": clv}}


PICKS = ([_pick("Win", 65, "Structural", ["platoon", "park"], "Hits", "agrees", 0.5)] * 6
         + [_pick("Loss", 65, "Structural", ["recent-form"], "Hits", "disagrees", -0.5)] * 6
         + [_pick("Loss", 75, "Situational", ["umpire"], "Total Bases", "agrees", -0.2)] * 2
         + [_pick("Push", 60, "Situational", ["park"], "Total Bases", "agrees", 0.0)])


def test_scorecard_slices_min_n_and_agreement():
    sc = build_scorecard(PICKS)
    assert sc["decided"] == 14                       # push excluded
    assert abs(sc["hit_rate"] - 6 / 14) < 1e-9
    assert sc["by_key_factor"]["platoon"] == {"n": 6, "hit_rate": 1.0, "avg_clv": 0.5}
    assert sc["by_key_factor"]["recent-form"]["hit_rate"] == 0.0
    assert "umpire" not in sc["by_key_factor"]       # n=2 < min_n
    assert sc["by_model_agreement"]["agrees"]["n"] == 8
    assert sc["by_confidence"]["60s"]["n"] == 12
    assert sc["note"] is None


def test_working_and_not_working_lines():
    sc = build_scorecard(PICKS)
    assert any(s.startswith("platoon (avg CLV +0.5") for s in sc["working"])
    assert any(s.startswith("recent-form (avg CLV -0.5") for s in sc["not_working"])


def test_insufficient_sample_says_so():
    sc = build_scorecard(PICKS[:4])
    assert sc["decided"] == 4
    assert sc["note"] == "insufficient sample — priors unchanged"
    assert "by_key_factor" not in sc
```

- [ ] **Step 2: Verify failure, implement `edge/scorecard.py`**

```python
"""The skill's nightly scorecard (pure): its own graded record, sliced the ways it
reasons — so every run starts by reading what's been working instead of from zero.
Small-sample honesty: slices need n >= min_n; below min_total decided picks the
scorecard says so and offers no slices at all."""
from collections import defaultdict


def _slice(rows_key_pairs, min_n):
    acc = defaultdict(lambda: {"n": 0, "wins": 0, "clv_sum": 0.0, "clv_n": 0})
    for keys, won, clv in rows_key_pairs:
        for k in keys:
            b = acc[k]
            b["n"] += 1
            b["wins"] += 1 if won else 0
            if clv is not None:
                b["clv_sum"] += clv
                b["clv_n"] += 1
    out = {}
    for k, b in acc.items():
        if b["n"] >= min_n:
            out[k] = {"n": b["n"], "hit_rate": b["wins"] / b["n"],
                      "avg_clv": round(b["clv_sum"] / b["clv_n"], 3) if b["clv_n"] else None}
    return out


def build_scorecard(pick_rows, min_n=5, min_total=10):
    decided = []
    for rec in pick_rows:
        f = rec.get("fields", {})
        if f.get("Result") not in ("Win", "Loss"):
            continue
        decided.append((f, f["Result"] == "Win",
                        float(f["CLV"]) if f.get("CLV") is not None else None))
    n = len(decided)
    if n < min_total:
        return {"generated_at": None, "decided": n,
                "note": "insufficient sample — priors unchanged"}

    def keyed(fn):
        return _slice([(fn(f) or ["Unknown"], won, clv) for f, won, clv in decided], min_n)

    by_factor = _slice([(f.get("Key Factors") or [], won, clv) for f, won, clv in decided], min_n)
    ranked = sorted(((k, v) for k, v in by_factor.items() if v["avg_clv"] is not None),
                    key=lambda kv: kv[1]["avg_clv"], reverse=True)
    fmt = lambda k, v: f"{k} (avg CLV {v['avg_clv']:+g}, {v['n']} picks)"
    return {
        "generated_at": None,
        "decided": n,
        "hit_rate": sum(1 for _, won, _ in decided if won) / n,
        "by_confidence": keyed(lambda f: [f"{int(f['Confidence %'] // 10) * 10}s"]
                               if f.get("Confidence %") is not None else None),
        "by_edge_type": keyed(lambda f: [f["Edge Type"]] if f.get("Edge Type") else None),
        "by_key_factor": by_factor,
        "by_prop_type": keyed(lambda f: [f["Prop Type"]] if f.get("Prop Type") else None),
        "by_model_agreement": keyed(lambda f: [f["Model Agreement"]]
                                    if f.get("Model Agreement") else None),
        "working": [fmt(k, v) for k, v in ranked[:2] if v["avg_clv"] > 0],
        "not_working": [fmt(k, v) for k, v in ranked[::-1][:2] if v["avg_clv"] < 0],
        "note": None,
    }
```

(`working` = top-2 positive-CLV factors, `not_working` = bottom-2 negative-CLV factors — a factor with positive CLV never appears under "not working" even when it's in the bottom two.)

- [ ] **Step 3: Run + commit** — `feat(skill): scorecard core — graded record sliced the way the skill reasons`.

---

### Task 9: Scorecard rides clv.yml; publish to Blob

**Files:**
- Modify: `edge/clv_run_cli.py` (after scoring: build + write `scorecard.json`), `.github/workflows/clv.yml` (Node publish step)
- Create: `scripts/publish-scorecard-blob.mjs`

- [ ] **Step 1:** In `clv_run_cli.main()`, after the existing summary print:

```python
    from datetime import datetime, timezone
    from edge.scorecard import build_scorecard
    try:
        table = open_picks_table()
        graded = table.all(formula="OR({Result}='Win',{Result}='Loss')")
        sc = build_scorecard(graded)
        sc["generated_at"] = datetime.now(timezone.utc).isoformat()
        with open("scorecard.json", "w", encoding="utf-8") as f:
            json.dump(sc, f)
        print(f"scorecard: {sc['decided']} decided picks")
    except Exception as e:
        print(f"scorecard build failed ({e}) — skipping publish")
```

(`json` already imported there; if not, add it.)

- [ ] **Step 2:** `scripts/publish-scorecard-blob.mjs` — copy of publish-ml-blob with `scorecard.json` → `skill/scorecard.json`, contentType `application/json`. `.github/workflows/clv.yml` gains Node setup + guarded publish step (same `if: hashFiles('scorecard.json') != ''` pattern as Task 5's workflow). Add `scorecard.json` to `.gitignore`.

- [ ] **Step 3:** Full pytest green; commit `feat(skill): nightly scorecard rides the CLV job; publishes skill/scorecard.json`. Trigger `gh workflow run clv.yml`, confirm green + `scorecard:` log line (with zero picks it prints the insufficient-sample scorecard — still publishes; that's correct). **Capture the published URL → `gh secret set SCORECARD_BLOB_URL --body "<url>"`** and note it for Task 10's Vercel env.

---

### Task 10: Export carries the scorecard (dashboard)

**Files:**
- Create: `dashboard/lib/scorecard.ts`
- Modify: `dashboard/lib/exportList.ts`, `dashboard/components/Header.tsx`, `dashboard/components/DashboardShell.tsx` (pass-through), `dashboard/app/page.tsx` (server fetch)
- Test: `dashboard/__tests__/exportList.test.ts` (append), `dashboard/__tests__/scorecard.test.ts` (new, loader shape only)

**Interfaces:**
- `loadScorecard(): Promise<Record<string, unknown> | null>` — `SCORECARD_BLOB_URL` env, null fail-soft (exact clone of `loadEvBoard`'s pattern).
- `buildExport(props, includeLines, scorecard)` — return shape changes from an array to **`{ scorecard: object | null, props: [...] }`** (the v3.3 packet envelope; Task 11 documents it). All existing item-shape rules unchanged.
- page.tsx fetches scorecard server-side alongside the board; Shell → Header → ExportButton prop-drills it; ExportButton passes it to buildExport.

- [ ] **Step 1: Failing tests** — append to `exportList.test.ts`:

```ts
  it("export envelope carries the scorecard and keeps blind rules", () => {
    const sc = { decided: 14, working: ["platoon (avg CLV +0.5, 6 picks)"] };
    const env = buildExport([exportProp()], false, sc);
    expect(env.scorecard).toEqual(sc);
    expect(Array.isArray(env.props)).toBe(true);
    expect((env.props[0] as Record<string, unknown>).line).toBeUndefined();
  });
  it("scorecard null when absent", () => {
    expect(buildExport([exportProp()]).scorecard).toBeNull();
  });
```

(Existing tests calling `buildExport([...])[0]` update to `.props[0]`.)

- [ ] **Step 2: Implement** — `buildExport(props, includeLines = false, scorecard: Record<string, unknown> | null = null)` wraps the existing mapped array as `{ scorecard, props: mapped }`. `lib/scorecard.ts` clones the loadEvBoard pattern with `SCORECARD_BLOB_URL`. `page.tsx`: `const scorecard = await loadScorecard();` passed into `DashboardShell` → `Header` → `ExportButton` (each gains an optional prop, default null). ExportButton's copy handler calls `buildExport(props, includeLines, scorecard)`.

- [ ] **Step 3:** Full dashboard suites + build green; commit `feat(skill): focus export opens with the skill's scorecard`.

---

### Task 11: Skill v3.3 + bundle; open PR-3

**Files:**
- Modify: `the-edge-SKILL-v3.0.md` · Regenerate: `the-edge.skill`

- [ ] **Step 1: Get the three new field IDs.** They exist once Task 9's `clv.yml` run provisioned them. The CONTROLLER queries the Airtable MCP (`get_table_schema` on base `appZnLemex9T5mqfj`, table `tblOW46BXyD7XyNlF`) and hands the three IDs (`Reveal Delta`, `Model Agreement`, `Data Gaps Hit`) to this task's dispatch — this task receives them as inputs, it does not fetch them.

- [ ] **Step 2: Edit `the-edge-SKILL-v3.0.md`** — version fields 3.2→3.3 everywhere identifying (frontmatter `version`, `last_updated` → `July 2026 (v3.3 — scorecard + calibrated anchor + decision logging)`, banner lines, Model Version value + field-note "Always \"v3.3\" from this version forward"); packet envelope note at the ingest step: *"The export is now an envelope `{scorecard, props}`. **Step 0.5 — read `scorecard` first:** it is your own graded record (hit rate and CLV by confidence, edge type, key factor, prop type, model agreement, plus working/not-working lines). Adjust your PRIORS accordingly — lean into what's working, demand more evidence where you've been losing — but never let it override tonight's blind read; it tunes weights, not conclusions. When it changes a call, say so. If it says 'insufficient sample', proceed unchanged."*; changelog notes that focus RANKING now runs on a learned calibrated probability (`cal_p`, champion/challenger gated) — cal_p is line-derived and stays OUT of the packet entirely (blind view remains `{mu, variance_class}`; verify `_to_reasoning_packet` unchanged), so the skill's only contract change from calibration is knowing the focus list is now calibrated-ranked; logging contract gains the three REQUIRED fields with their IDs: Reveal Delta (revealed line − your Blind Projection), Model Agreement (`agrees`/`disagrees`/`no_model` vs the packet's model lean), Data Gaps Hit (comma-joined tags); changelog v3.3 entry.
- [ ] **Step 3: Rebuild bundle** (Python zipfile one-liner, PR #18's lesson), verify namelist, commit `feat(skill): v3.3 — scorecard priors, calibrated anchor, decision-data logging`, push, PR-3 (`feat/skill-feedback`), merge.

---

### Task 12: Verify + gates (manual)

- [ ] Suites green on main (pytest + vitest + tsc + build). Vercel env: `SCORECARD_BLOB_URL` added (`npx vercel env add SCORECARD_BLOB_URL production`). **Deploy needs explicit user OK** (`cd dashboard && npx vercel --prod --yes`). Post-deploy: export copies an envelope with `scorecard` (insufficient-sample note until picks exist) and no line-derived keys in props.
- [ ] **User uploads `the-edge.skill` (v3.3)** and confirms the banner.
- [ ] Record outcomes: dataset manifest rows; calibrate-model gate decision + loss table; scorecard URL. Update memory (`the-edge-verdict-pack` → learning layer status).

## Out of scope (per spec)

GBM/full-feature model · auto-revision of the skill file · NBA features · Kelly on cal_p · retro feature backfill.
