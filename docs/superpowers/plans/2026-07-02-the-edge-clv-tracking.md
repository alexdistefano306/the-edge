# The Edge — CLV Tracking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Score every logged pick against its closing line automatically each night (closing line = last archived snapshot containing the prop), write the result onto the pick's Airtable row, and show a CLV tab on the dashboard with a BET-vs-NO-BET selectivity comparison.

**Architecture:** Mirrors the existing settle pattern exactly: `edge/clv.py` (pure logic + injectable-table client, offline-testable) + `edge/clv_run_cli.py` (real network: Vercel Blob listing + Airtable) + `.github/workflows/clv.yml` (~4 am ET). The Airtable fields self-provision via the Metadata API on the job's first run (no manual clicking). Dashboard adds `/api/clv` + pure `lib/clv.ts` summary + a compact CLV tab.

**Tech Stack:** Python 3.12 / pytest / pyairtable / requests · TypeScript 5.5 / Next.js 14 / Vitest · Vercel Blob REST API · GitHub Actions.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-02-the-edge-clv-tracking-design.md`. Airtable base `appZnLemex9T5mqfj`, Picks table `tblOW46BXyD7XyNlF`.
- New Picks fields (exact names/types): `Closing Line` (number, precision 1), `CLV` (number, precision 1), `Closing Captured At` (singleLineText).
- **Emptiness sentinel is `Closing Captured At` (text), NOT `CLV`** — in Airtable formulas a number field containing `0` satisfies `{CLV}=BLANK()`, so filtering on CLV would refetch zero-CLV picks forever. Text-blank checks are reliable.
- CLV sign convention: positive = market moved toward the pick. OVER: `closing − pick_line`; UNDER: `pick_line − closing`.
- Join key = `player.lower().strip() + "|" + prop_type.lower().strip()` — line and book are NOT join keys (same convention as `dashboard/lib/slipBuilder.ts` `pickKey`).
- All dates are **ET** calendar dates (`zoneinfo` in Python, `etDateString` in TS).
- Fill-empty-only writes; job exits non-zero on unexpected errors; 3-day lookback self-heals missed nights.
- Never commit secrets. Merge ≠ live: prod deploy is `cd dashboard && npx vercel --prod --yes` with explicit per-session OK (final task only).
- Commands run from repo root; Windows shell — `cd dashboard` then the command. Tests: `python -m pytest tests/ -q` · `cd dashboard` + `npx vitest run` · `npx tsc --noEmit`.
- Conventional commits, no `Co-Authored-By` trailer. PR-1 = Tasks 1–5 (branch `feat/clv-job`), PR-2 = Tasks 6–8 (branch `feat/clv-tab`), Task 9 = verify + deploy.

---

### Task 1: Pure CLV core — keys, stamp parsing, closing lines, per-pick CLV

**Files:**
- Create: `edge/clv.py`
- Test: `tests/test_clv.py`

**Interfaces:**
- Produces: `pick_key(player: str, prop_type: str) -> str`; `stamp_to_et_date(pathname: str) -> str | None` (`lines/2026-07-03T02-30-00-000Z.json` → `"2026-07-02"`); `closing_lines(snapshots: list[dict]) -> dict[str, dict]` (key → `{"line": float, "captured_at": str}`); `clv_for_pick(fields: dict, closing: dict) -> dict | None` (→ `{"Closing Line", "CLV", "Closing Captured At"}` patch fields or None).
- Snapshot dict shape (what `scripts/publish-blob.mjs` writes): `{"captured_at": "<ISO>", "props": [{"player", "prop_type", "line", "book", ...}]}`.

- [ ] **Step 1: Create the PR-1 branch**

```bash
git checkout main
git pull
git checkout -b feat/clv-job
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_clv.py`:

```python
from edge.clv import pick_key, stamp_to_et_date, closing_lines, clv_for_pick

SNAP1 = {"captured_at": "2026-07-02T20:00:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 6.5, "book": "Underdog"},
    {"player": "Riley Greene", "prop_type": "Total Bases", "line": 1.5, "book": "PrizePicks"},
]}
SNAP2 = {"captured_at": "2026-07-02T23:30:00Z", "props": [
    {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.0, "book": "Underdog"},
    # Riley Greene pulled -> his game locked; SNAP1 holds his closing line
]}


def test_pick_key_normalizes_case_and_whitespace():
    assert pick_key(" Kevin Gausman ", "Strikeouts") == "kevin gausman|strikeouts"


def test_stamp_to_et_date_converts_utc_stamp_to_et_calendar_date():
    # 02:30 UTC on the 3rd = 22:30 ET on the 2nd -> slate date 2026-07-02
    assert stamp_to_et_date("lines/2026-07-03T02-30-00-000Z.json") == "2026-07-02"
    assert stamp_to_et_date("lines/2026-07-02T16-00-00-000Z.json") == "2026-07-02"


def test_stamp_to_et_date_none_on_junk():
    assert stamp_to_et_date("lines/not-a-stamp.json") is None
    assert stamp_to_et_date("board.json") is None


def test_closing_lines_keeps_last_appearance():
    closing = closing_lines([SNAP1, SNAP2])
    assert closing["kevin gausman|strikeouts"] == {"line": 7.0, "captured_at": "2026-07-02T23:30:00Z"}
    assert closing["riley greene|total bases"] == {"line": 1.5, "captured_at": "2026-07-02T20:00:00Z"}


def _pick(direction, line, player="Kevin Gausman", prop="Strikeouts"):
    return {"Player": player, "Prop Type": prop, "Line": line, "Direction": direction}


def test_clv_positive_when_over_line_rises():
    patch = clv_for_pick(_pick("Over", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch == {"Closing Line": 7.0, "CLV": 0.5, "Closing Captured At": "2026-07-02T23:30:00Z"}


def test_clv_negative_when_under_line_rises():
    patch = clv_for_pick(_pick("Under", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch["CLV"] == -0.5


def test_clv_zero_when_line_never_moved_is_real_data():
    patch = clv_for_pick(_pick("Over", 7.0), closing_lines([SNAP1, SNAP2]))
    assert patch["CLV"] == 0.0


def test_clv_none_when_prop_never_snapshotted_or_line_missing():
    closing = closing_lines([SNAP1, SNAP2])
    assert clv_for_pick(_pick("Over", 6.5, player="Nobody"), closing) is None
    assert clv_for_pick(_pick("Over", 0), closing) is None
```

- [ ] **Step 3: Run to verify failure**

Run: `python -m pytest tests/test_clv.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.clv'`.

- [ ] **Step 4: Implement `edge/clv.py`**

```python
"""Closing-line-value scoring (pure logic). The closing line for a prop is its line in
the LAST archived snapshot that still contains it — DFS apps pull a prop when its game
locks, so last-seen ~= close within the 30-min snapshot cadence. CLV is signed so
positive always means the market moved toward the pick. Network lives in clv_run_cli."""
import re

STAMP_RE = re.compile(r"lines/(\d{4}-\d{2}-\d{2})T(\d{2})-(\d{2})-(\d{2})-(\d+)Z\.json$")


def pick_key(player, prop_type):
    """Join key: player|prop_type, lowered/trimmed. Line and book are NOT keys —
    same convention as the dashboard's slipBuilder.pickKey."""
    return f"{str(player).lower().strip()}|{str(prop_type).lower().strip()}"


def stamp_to_et_date(pathname):
    """A snapshot blob pathname -> its ET slate date, or None if it isn't a snapshot.
    Scans only run ~noon-11:30pm ET, so the capture's ET calendar date IS the slate date."""
    m = STAMP_RE.search(str(pathname))
    if not m:
        return None
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    date, hh, mm, ss, _ms = m.groups()
    utc = datetime.fromisoformat(f"{date}T{hh}:{mm}:{ss}+00:00")
    return utc.astimezone(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def closing_lines(snapshots):
    """Snapshot dicts (chronological order) -> {key: {line, captured_at}} where each
    key holds its LAST appearance. Later snapshots overwrite earlier ones."""
    closing = {}
    for snap in snapshots:
        at = snap.get("captured_at")
        for p in snap.get("props", []):
            if p.get("line") is None:
                continue
            closing[pick_key(p["player"], p["prop_type"])] = {
                "line": float(p["line"]), "captured_at": at,
            }
    return closing


def clv_for_pick(fields, closing):
    """Airtable pick fields -> the CLV patch, or None when unscorable (no logged line,
    or the prop never appeared in a snapshot). CLV 0.0 is real data (matched the close)."""
    try:
        line = float(fields.get("Line") or 0)
    except (TypeError, ValueError):
        return None
    if line <= 0:
        return None
    hit = closing.get(pick_key(fields.get("Player", ""), fields.get("Prop Type", "")))
    if hit is None:
        return None
    close = hit["line"]
    under = str(fields.get("Direction", "")).lower().startswith("u")
    clv = (line - close) if under else (close - line)
    return {"Closing Line": close, "CLV": round(clv, 1), "Closing Captured At": hit["captured_at"]}
```

- [ ] **Step 5: Run to verify pass**

Run: `python -m pytest tests/test_clv.py -q`
Expected: ALL PASS.

- [ ] **Step 6: Commit**

```bash
git add edge/clv.py tests/test_clv.py
git commit -m "feat(clv): pure core — join key, snapshot stamp parsing, closing lines, signed CLV"
```

---

### Task 2: Picks client + `score_pending` orchestration

**Files:**
- Modify: `edge/clv.py` (append)
- Test: `tests/test_clv.py` (append)

**Interfaces:**
- Consumes: Task 1's `closing_lines`, `clv_for_pick`.
- Produces: `PicksClvClient(table)` with `get_unscored(dates: list[str]) -> list[record]` and `write(record_id, patch) -> None`; `score_pending(client, snapshots) -> dict` returning `{"scored": int, "pending": int, "skipped": int}` (pending = no closing line yet; skipped = no logged line).
- Fill-empty-only is enforced by the fetch formula: `{Closing Captured At}=''` (text sentinel — see Global Constraints for why not `{CLV}=BLANK()`).

- [ ] **Step 1: Write the failing tests** (append to `tests/test_clv.py`)

```python
from edge.clv import PicksClvClient, score_pending


class FakeTable:
    def __init__(self, records):
        self._records = records
        self.updates = []
        self.formula = None

    def all(self, formula=None):
        self.formula = formula
        return self._records

    def update(self, record_id, fields):
        self.updates.append((record_id, fields))


def _rec(rec_id, player, prop, line, direction, game_date="2026-07-02"):
    return {"id": rec_id, "fields": {"Player": player, "Prop Type": prop, "Line": line,
                                     "Direction": direction, "Game Date": game_date}}


def test_get_unscored_formula_uses_text_sentinel_and_dates():
    t = FakeTable([])
    PicksClvClient(t).get_unscored(["2026-07-01", "2026-07-02"])
    assert "{Closing Captured At}=''" in t.formula
    assert "{Game Date}='2026-07-01'" in t.formula and "{Game Date}='2026-07-02'" in t.formula
    assert "{Line}>0" in t.formula


def test_score_pending_writes_scored_counts_pending_and_skipped():
    recs = [
        _rec("r1", "Kevin Gausman", "Strikeouts", 6.5, "Over"),   # scorable -> +0.5
        _rec("r2", "Nobody", "Hits", 1.5, "Over"),                # never snapshotted -> pending
        _rec("r3", "Kevin Gausman", "Strikeouts", 0, "Over"),     # no logged line -> skipped
    ]
    t = FakeTable(recs)
    summary = score_pending(PicksClvClient(t), ["2026-07-02"], [SNAP1, SNAP2])
    assert summary == {"scored": 1, "pending": 1, "skipped": 1}
    assert t.updates == [("r1", {"Closing Line": 7.0, "CLV": 0.5,
                                 "Closing Captured At": "2026-07-02T23:30:00Z"})]
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_clv.py -q`
Expected: FAIL — `ImportError: cannot import name 'PicksClvClient'`.

- [ ] **Step 3: Implement** (append to `edge/clv.py`)

```python
class PicksClvClient:
    """Injectable-table client (real pyairtable Table or a fake), mirroring
    edge/bets.BetsClient. Fill-empty-only is enforced at fetch time: only rows whose
    Closing Captured At is blank are candidates, so re-runs are idempotent. The text
    field is the sentinel because a number field holding 0 satisfies {CLV}=BLANK()
    in Airtable formulas — zero-CLV picks would be refetched forever."""

    def __init__(self, table):
        self.table = table

    def get_unscored(self, dates):
        days = ",".join(f"{{Game Date}}='{d}'" for d in dates)
        formula = f"AND({{Closing Captured At}}='', {{Line}}>0, OR({days}))"
        return self.table.all(formula=formula)

    def write(self, record_id, patch):
        return self.table.update(record_id, patch)


def score_pending(client, dates, snapshots):
    """Score every candidate pick (Game Date in `dates`, not yet scored) against the
    closing lines. Returns {"scored", "pending", "skipped"}: scored = patch written;
    pending = prop never appeared in a snapshot (retried next night while inside the
    lookback window); skipped = unusable line despite the fetch filter."""
    closing = closing_lines(snapshots)
    scored = pending = skipped = 0
    for rec in client.get_unscored(dates):
        fields = rec.get("fields", {})
        try:
            line_ok = float(fields.get("Line") or 0) > 0
        except (TypeError, ValueError):
            line_ok = False
        if not line_ok:
            skipped += 1
            continue
        patch = clv_for_pick(fields, closing)
        if patch is None:
            pending += 1
            continue
        client.write(rec["id"], patch)
        scored += 1
    return {"scored": scored, "pending": pending, "skipped": skipped}
```

- [ ] **Step 4: Run to verify pass**

Run: `python -m pytest tests/test_clv.py -q`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/clv.py tests/test_clv.py
git commit -m "feat(clv): picks client + score_pending orchestration (fill-empty-only)"
```

---

### Task 3: Field self-provisioning + snapshot selection helpers

**Files:**
- Modify: `edge/clv.py` (append `snapshot_paths_for_dates`)
- Create: `edge/clv_fields.py`
- Test: `tests/test_clv.py` (append)

**Interfaces:**
- Produces: `snapshot_paths_for_dates(pathnames: list[str], dates: set[str]) -> list[str]` (sorted chronologically — ISO-derived stamps sort lexicographically); `edge/clv_fields.py: ensure_clv_fields(api_key, base_id, table_id, http=requests) -> list[str]` (returns names it created; idempotent — reads schema first, creates only missing fields).
- Airtable Metadata API: `GET https://api.airtable.com/v0/meta/bases/{base}/tables` (find table, read `fields[].name`); `POST .../tables/{table}/fields` with e.g. `{"name": "CLV", "type": "number", "options": {"precision": 1}}` / `{"name": "Closing Captured At", "type": "singleLineText"}`. Requires PAT scope `schema.bases:write` — on 403, raise `RuntimeError` with the exact message in the code below.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_clv.py`)

```python
from edge.clv import snapshot_paths_for_dates
from edge.clv_fields import ensure_clv_fields


def test_snapshot_paths_filters_by_et_date_and_sorts():
    paths = [
        "lines/2026-07-03T02-30-00-000Z.json",   # 22:30 ET on the 2nd -> in
        "lines/2026-07-02T16-00-00-000Z.json",   # noon ET on the 2nd -> in
        "lines/2026-07-01T20-00-00-000Z.json",   # the 1st -> out
        "board.json",                             # not a snapshot -> out
    ]
    got = snapshot_paths_for_dates(paths, {"2026-07-02"})
    assert got == ["lines/2026-07-02T16-00-00-000Z.json", "lines/2026-07-03T02-30-00-000Z.json"]


class FakeHttp:
    """Stub for the two Metadata API calls ensure_clv_fields makes."""
    def __init__(self, existing_fields):
        self.posted = []
        self._existing = existing_fields

    def get(self, url, headers=None, timeout=None):
        return _Resp(200, {"tables": [{"id": "tblOW46BXyD7XyNlF",
                                       "fields": [{"name": n} for n in self._existing]}]})

    def post(self, url, headers=None, json=None, timeout=None):
        self.posted.append(json)
        return _Resp(200, {"id": "fldNEW"})


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


def test_ensure_clv_fields_creates_only_missing():
    http = FakeHttp(existing_fields=["Player", "CLV"])   # CLV already there
    created = ensure_clv_fields("key", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Closing Line", "Closing Captured At"]
    assert {p["name"] for p in http.posted} == {"Closing Line", "Closing Captured At"}


def test_ensure_clv_fields_noop_when_all_exist():
    http = FakeHttp(existing_fields=["Closing Line", "CLV", "Closing Captured At"])
    assert ensure_clv_fields("key", "b", "tblOW46BXyD7XyNlF", http=http) == []
    assert http.posted == []
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_clv.py -q`
Expected: FAIL — no `snapshot_paths_for_dates` / no module `edge.clv_fields`.

- [ ] **Step 3: Implement**

Append to `edge/clv.py`:

```python
def snapshot_paths_for_dates(pathnames, dates):
    """Blob pathnames -> the snapshot paths whose ET slate date is in `dates`,
    chronologically sorted (the stamps are fixed-width ISO-derived, so lexicographic
    order IS time order)."""
    return sorted(p for p in pathnames if stamp_to_et_date(p) in dates)
```

Create `edge/clv_fields.py`:

```python
"""Self-provision the three CLV fields on the Picks table via Airtable's Metadata API.
Idempotent: reads the schema and creates only what's missing, so the nightly job can
call it unconditionally. Needs a PAT with schema.bases:write scope."""
import requests

CLV_FIELDS = [
    {"name": "Closing Line", "type": "number", "options": {"precision": 1}},
    {"name": "CLV", "type": "number", "options": {"precision": 1}},
    {"name": "Closing Captured At", "type": "singleLineText"},
]


def ensure_clv_fields(api_key, base_id, table_id, http=requests):
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    r = http.get(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables",
                 headers=headers, timeout=30)
    if r.status_code == 403:
        raise RuntimeError(
            "Airtable PAT lacks schema.bases:write — add the scope at airtable.com/create/tokens, "
            "or create the 3 fields via the Airtable MCP/UI: Closing Line (number, precision 1), "
            "CLV (number, precision 1), Closing Captured At (single line text)")
    if r.status_code >= 300:
        raise RuntimeError(f"schema read failed ({r.status_code})")
    tables = r.json().get("tables", [])
    table = next((t for t in tables if t.get("id") == table_id), None)
    if table is None:
        raise RuntimeError(f"table {table_id} not found in base {base_id}")
    existing = {f["name"] for f in table.get("fields", [])}
    created = []
    for spec in CLV_FIELDS:
        if spec["name"] in existing:
            continue
        resp = http.post(f"https://api.airtable.com/v0/meta/bases/{base_id}/tables/{table_id}/fields",
                         headers=headers, json=spec, timeout=30)
        if resp.status_code >= 300:
            raise RuntimeError(f"field create failed ({resp.status_code}): {spec['name']}")
        created.append(spec["name"])
    return created
```

- [ ] **Step 4: Run to verify pass**

Run: `python -m pytest tests/test_clv.py -q`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/clv.py edge/clv_fields.py tests/test_clv.py
git commit -m "feat(clv): snapshot date filtering + idempotent Airtable field provisioning"
```

---

### Task 4: The CLI — Blob listing, downloads, and the run

**Files:**
- Create: `edge/clv_run_cli.py`
- Test: none new (network shell, mirroring `edge/settle_run_cli.py` which is also untested; all logic it calls is covered by Tasks 1–3)

**Interfaces:**
- Consumes: `snapshot_paths_for_dates`, `PicksClvClient`, `score_pending` (edge/clv.py); `ensure_clv_fields` (edge/clv_fields.py); env `AIRTABLE_API_KEY`, `BLOB_READ_WRITE_TOKEN`, optional `AIRTABLE_BASE_ID` / `AIRTABLE_PICKS_TABLE_ID`.
- Vercel Blob REST: `GET https://blob.vercel-storage.com?prefix=lines/&limit=1000` with header `authorization: Bearer <token>` → `{"blobs": [{"pathname", "url", ...}], "cursor", "hasMore"}`; paginate with `&cursor=`. Snapshot files themselves are public — plain GET on each `url`.

- [ ] **Step 1: Implement `edge/clv_run_cli.py`**

```python
"""CLI: score last night's picks against their closing lines (CLV, Build: clv).

Run:  python -m edge.clv_run_cli

Requires AIRTABLE_API_KEY + BLOB_READ_WRITE_TOKEN (and optionally AIRTABLE_BASE_ID /
AIRTABLE_PICKS_TABLE_ID). Looks back 3 ET days so a missed night self-heals; writes are
fill-empty-only so re-runs are idempotent. Fails loudly (non-zero) on unexpected errors.
Behind a TLS-intercepting proxy, set REQUESTS_CA_BUNDLE (see README)."""
import os
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from edge.airtable import BASE_ID, TABLE_ID
from edge.clv import snapshot_paths_for_dates, PicksClvClient, score_pending
from edge.clv_fields import ensure_clv_fields

BLOB_LIST_URL = "https://blob.vercel-storage.com"


def target_dates(lookback=3):
    """The last `lookback` ET slate dates ending yesterday (the job runs ~4am ET)."""
    today = datetime.now(ZoneInfo("America/New_York")).date()
    return [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(lookback, 0, -1)]


def list_snapshot_paths(token):
    """All blob pathnames under lines/, with their public URLs, following the cursor."""
    paths, cursor = {}, None
    while True:
        params = {"prefix": "lines/", "limit": "1000"}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(BLOB_LIST_URL, params=params,
                         headers={"authorization": f"Bearer {token}"}, timeout=60)
        r.raise_for_status()
        body = r.json()
        for b in body.get("blobs", []):
            paths[b["pathname"]] = b["url"]
        if not body.get("hasMore"):
            return paths
        cursor = body.get("cursor")


def open_picks_table():
    from pyairtable import Table
    key = os.environ["AIRTABLE_API_KEY"]
    base = os.environ.get("AIRTABLE_BASE_ID", BASE_ID)
    table = os.environ.get("AIRTABLE_PICKS_TABLE_ID", TABLE_ID)
    return Table(key, base, table)


def main():
    api_key = os.environ["AIRTABLE_API_KEY"]
    blob_token = os.environ["BLOB_READ_WRITE_TOKEN"]
    base = os.environ.get("AIRTABLE_BASE_ID", BASE_ID)
    table_id = os.environ.get("AIRTABLE_PICKS_TABLE_ID", TABLE_ID)

    created = ensure_clv_fields(api_key, base, table_id)
    if created:
        print(f"Provisioned Picks fields: {', '.join(created)}")

    dates = target_dates()
    by_path = list_snapshot_paths(blob_token)
    wanted = snapshot_paths_for_dates(list(by_path), set(dates))
    print(f"Dates {dates[0]}..{dates[-1]}: {len(wanted)} snapshots")

    snapshots = []
    for path in wanted:
        r = requests.get(by_path[path], timeout=60)
        r.raise_for_status()
        snapshots.append(r.json())

    summary = score_pending(PicksClvClient(open_picks_table()), dates, snapshots)
    print(f"Scored: {summary['scored']}  "
          f"No closing line yet: {summary['pending']}  "
          f"Skipped (no line): {summary['skipped']}")


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Sanity checks**

Run: `python -m pytest tests/ -q` — ALL PASS (nothing regressed).
Run: `python -c "from edge.clv_run_cli import target_dates; print(target_dates())"` — prints the last 3 ET dates ending yesterday.

- [ ] **Step 3: Commit**

```bash
git add edge/clv_run_cli.py
git commit -m "feat(clv): CLI — blob snapshot listing, field provisioning, nightly scoring run"
```

---

### Task 5: `clv.yml` workflow + runbook note; open PR-1

**Files:**
- Create: `.github/workflows/clv.yml`
- Modify: `docs/the-edge-runbook.md` (nightly-loop list)

- [ ] **Step 1: Create `.github/workflows/clv.yml`**

```yaml
name: clv

# Score last night's picks against their closing lines (CLV). The closing line is a
# prop's line in the last lines/*.json snapshot that still contains it (DFS apps pull
# props at lock). Writes Closing Line / CLV / Closing Captured At onto each pick's
# Airtable row — fill-empty-only, so re-runs are idempotent, with a 3-day lookback to
# self-heal a missed night. Own workflow (not settle.yml) so a CLV failure can't block
# slip settlement.

on:
  schedule:
    - cron: "0 8 * * *"   # ~4am ET — after the last games lock and the final snapshot
  workflow_dispatch: {}   # manual run

concurrency:
  group: edge-clv
  cancel-in-progress: false

jobs:
  clv:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v5

      - name: Set up Python
        uses: actions/setup-python@v6
        with:
          python-version: "3.12"

      - name: Install Python deps
        run: pip install -r requirements.txt

      - name: Score picks vs closing lines
        env:
          AIRTABLE_API_KEY: ${{ secrets.AIRTABLE_API_KEY }}
          BLOB_READ_WRITE_TOKEN: ${{ secrets.BLOB_READ_WRITE_TOKEN }}
        run: python -m edge.clv_run_cli
```

(Both secrets already exist in the repo — `AIRTABLE_API_KEY` from settle.yml, `BLOB_READ_WRITE_TOKEN` from scan.yml.)

- [ ] **Step 2: Add the runbook line**

In `docs/the-edge-runbook.md`, in the "Nightly loop" numbered list, append after the settle step (step 9):

```markdown
10. **CLV** runs overnight too (`clv.yml`, ~4am ET) and scores every pick against its
    closing line — see the dashboard's **CLV** tab. Positive avg CLV (and BET picks
    beating NO-BET picks) is the leading indicator the edge is real, long before
    win/loss records mean anything.
```

- [ ] **Step 3: Commit + open PR-1**

```bash
git add .github/workflows/clv.yml docs/the-edge-runbook.md
git commit -m "feat(clv): nightly workflow + runbook note"
git push -u origin feat/clv-job
gh pr create --title "feat: CLV tracking — nightly closing-line scoring job" --body "edge/clv.py (pure) + clv_run_cli + clv.yml per docs/superpowers/specs/2026-07-02-the-edge-clv-tracking-design.md. Fields self-provision via the Airtable Metadata API; fill-empty-only writes; 3-day lookback."
```

After review: `gh pr merge --merge`. Then trigger a first run to provision the fields and prove the plumbing (safe with zero picks — it just prints `Scored: 0`):

```bash
gh workflow run clv.yml
```

Wait ~2 minutes, then: `gh run list --workflow=clv.yml --limit 1` — expect `completed success`. View the log (`gh run view --log`) and confirm it printed `Provisioned Picks fields: Closing Line, CLV, Closing Captured At` (first run only) and the `Scored: …` summary line. **If it failed with the PAT-scope RuntimeError:** create the three fields via the Airtable MCP or UI exactly as named in Global Constraints, then re-run.

---

### Task 6: Dashboard — CLV fields on `SkillPick` + windowed picks fetch (PR-2)

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (`SkillPick`, `fieldsToPick`, new `listPicksForDates`)
- Test: `dashboard/__tests__/picksServer.test.ts` (append)

**Interfaces:**
- Produces: `SkillPick` gains `closing_line: number | null; clv: number | null;` (0 is a real value — only `undefined`/`null` map to null). `listPicksForDates(dates: string[], o?) -> Promise<SkillPick[]>` — OR-of-dates `filterByFormula`, offset pagination, no client-side date filter (callers pass exact dates).

- [ ] **Step 1: Create the PR-2 branch**

```bash
git checkout main
git pull
git checkout -b feat/clv-tab
```

- [ ] **Step 2: Write the failing tests** (append to `dashboard/__tests__/picksServer.test.ts`; reuse its existing `env` fixture or define `const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "b", AIRTABLE_PICKS_TABLE_ID: "t" };`)

```ts
  it("fieldsToPick maps CLV fields, preserving zero", () => {
    const p = fieldsToPick({ fields: { Player: "A", "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Game Date": "2026-07-02", "Closing Line": 1.5, CLV: 0 } });
    expect(p.closing_line).toBe(1.5);
    expect(p.clv).toBe(0);          // matched the close — real data, not null
  });
  it("fieldsToPick leaves CLV null when unscored", () => {
    const p = fieldsToPick({ fields: { Player: "A", "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Game Date": "2026-07-02" } });
    expect(p.closing_line).toBeNull();
    expect(p.clv).toBeNull();
  });
  it("listPicksForDates ORs the dates server-side and follows the cursor", async () => {
    const rec = (player: string) => ({ fields: { Player: player, "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Game Date": "2026-07-01", CLV: 0.5, "Closing Line": 2.0 } });
    const pages = [{ records: [rec("A")], offset: "cur1" }, { records: [rec("B")] }];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const picks = await listPicksForDates(["2026-07-01", "2026-07-02"], { fetchImpl, env });
    expect(picks).toHaveLength(2);
    expect(decodeURIComponent(urls[0])).toContain("OR({Game Date}='2026-07-01',{Game Date}='2026-07-02')");
    expect(urls[1]).toContain("offset=cur1");
    expect(picks[0].clv).toBe(0.5);
  });
```

- [ ] **Step 3: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/picksServer.test.ts`
Expected: FAIL — `closing_line` undefined; `listPicksForDates` not exported.

- [ ] **Step 4: Implement in `dashboard/lib/airtableServer.ts`**

Extend the `SkillPick` interface (after `bet_status`):

```ts
  closing_line: number | null;    // from the nightly CLV job; null until scored
  clv: number | null;             // signed, positive = beat the close; 0 = matched (real data)
```

In `fieldsToPick`, add before the closing brace of the returned object:

```ts
    closing_line: f["Closing Line"] === undefined || f["Closing Line"] === null ? null : Number(f["Closing Line"]),
    clv: f["CLV"] === undefined || f["CLV"] === null ? null : Number(f["CLV"]),
```

Add after `listTodaysPicks`:

```ts
/** Picks for an explicit set of ET game dates (the CLV tab's window). Server-side
 * OR-of-dates filter + offset pagination — mirrors listTodaysPicks. */
export async function listPicksForDates(
  dates: string[], o: { fetchImpl?: typeof fetch; env?: PicksEnv } = {},
): Promise<SkillPick[]> {
  const e = cfgPicks(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const out: SkillPick[] = [];
  let offset: string | undefined;
  const formula = encodeURIComponent(`OR(${dates.map((d) => `{Game Date}='${d}'`).join(",")})`);
  do {
    const url = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${e.AIRTABLE_PICKS_TABLE_ID}`
      + `?pageSize=100&filterByFormula=${formula}`
      + (offset ? `&offset=${encodeURIComponent(offset)}` : "");
    const res = await fetchImpl(url, { method: "GET", headers: { Authorization: `Bearer ${e.AIRTABLE_API_KEY}` } });
    if (!res.ok) throw new Error(`airtable ${res.status}`);
    const data = await res.json() as { records?: { fields: Record<string, unknown> }[]; offset?: string };
    out.push(...(data.records ?? []).map(fieldsToPick));
    offset = data.offset;
  } while (offset);
  return out;
}
```

- [ ] **Step 5: Run all dashboard tests + types**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS (if another test constructs a `SkillPick` literal — e.g. slipBuilder.test.ts's `pick` helper — add `closing_line: null, clv: null,` to it).

- [ ] **Step 6: Commit**

```bash
git add dashboard/lib/airtableServer.ts dashboard/__tests__/picksServer.test.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(clv): CLV fields on SkillPick + windowed listPicksForDates"
```

---

### Task 7: `lib/clv.ts` — the summary math

**Files:**
- Create: `dashboard/lib/clv.ts`
- Test: `dashboard/__tests__/clv.test.ts`

**Interfaces:**
- Consumes: `SkillPick` (with `clv`, `bet_status`) from `./airtableServer`.
- Produces: `interface ClvGroup { scored: number; avgClv: number; beatRate: number }`, `interface ClvSummary { scored: number; avgClv: number; beat: number; matched: number; behind: number; bet: ClvGroup | null; noBet: ClvGroup | null; byPropType: Record<string, ClvGroup> }`, `summarizeClv(picks: SkillPick[]): ClvSummary`. Grouping: `bet_status` containing "NO" → noBet; any other non-null status → bet; null status → neither group (still in totals).

- [ ] **Step 1: Write the failing tests**

Create `dashboard/__tests__/clv.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { summarizeClv } from "@/lib/clv";
import type { SkillPick } from "@/lib/airtableServer";

function pk(clv: number | null, bet_status: string | null, prop_type = "Strikeouts"): SkillPick {
  return { player: "A", prop_type, line: 6.5, direction: "over", confidence: 65,
    team: null, opponent: null, game_date: "2026-07-02", result: "Pending",
    bet_status, closing_line: clv == null ? null : 6.5 + clv, clv };
}

describe("summarizeClv", () => {
  it("counts beat/matched/behind and averages only scored picks", () => {
    const s = summarizeClv([pk(0.5, "BET"), pk(0, "BET"), pk(-1.0, "NO BET"), pk(null, "BET")]);
    expect(s.scored).toBe(3);                       // null CLV excluded
    expect(s.beat).toBe(1);
    expect(s.matched).toBe(1);
    expect(s.behind).toBe(1);
    expect(s.avgClv).toBeCloseTo((0.5 + 0 - 1.0) / 3, 6);
  });
  it("splits BET-ish vs NO BET for the selectivity row", () => {
    const s = summarizeClv([pk(0.5, "STRONG BET"), pk(0.5, "BET"), pk(-0.5, "NO BET")]);
    expect(s.bet!.scored).toBe(2);
    expect(s.bet!.avgClv).toBeCloseTo(0.5, 6);
    expect(s.bet!.beatRate).toBeCloseTo(1, 6);
    expect(s.noBet!.scored).toBe(1);
    expect(s.noBet!.avgClv).toBeCloseTo(-0.5, 6);
  });
  it("groups are null when empty; unstatused picks count in totals only", () => {
    const s = summarizeClv([pk(0.5, null)]);
    expect(s.scored).toBe(1);
    expect(s.bet).toBeNull();
    expect(s.noBet).toBeNull();
  });
  it("byPropType breaks down per prop", () => {
    const s = summarizeClv([pk(0.5, "BET", "Hits"), pk(-0.5, "BET", "Hits"), pk(1.0, "BET")]);
    expect(s.byPropType["Hits"].scored).toBe(2);
    expect(s.byPropType["Hits"].avgClv).toBeCloseTo(0, 6);
    expect(s.byPropType["Strikeouts"].avgClv).toBeCloseTo(1.0, 6);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/clv.test.ts`
Expected: FAIL — module `@/lib/clv` not found.

- [ ] **Step 3: Implement `dashboard/lib/clv.ts`**

```ts
import type { SkillPick } from "./airtableServer";

export interface ClvGroup { scored: number; avgClv: number; beatRate: number; }

export interface ClvSummary {
  scored: number; avgClv: number;
  beat: number; matched: number; behind: number;
  bet: ClvGroup | null;       // STRONG BET + BET
  noBet: ClvGroup | null;     // NO BET
  byPropType: Record<string, ClvGroup>;
}

function group(picks: SkillPick[]): ClvGroup | null {
  const scored = picks.filter((p) => p.clv != null);
  if (scored.length === 0) return null;
  const sum = scored.reduce((a, p) => a + (p.clv as number), 0);
  const beat = scored.filter((p) => (p.clv as number) > 0).length;
  return { scored: scored.length, avgClv: sum / scored.length, beatRate: beat / scored.length };
}

/** Summarize closing-line value across picks. CLV 0 is "matched the close" (scored);
 * null is "not scored yet" (excluded everywhere). The bet/noBet split is the
 * selectivity check: BET picks beating the close while NO-BETs don't is direct
 * evidence the skill's discrimination is real. */
export function summarizeClv(picks: SkillPick[]): ClvSummary {
  const scored = picks.filter((p) => p.clv != null);
  const sum = scored.reduce((a, p) => a + (p.clv as number), 0);
  const byPropType: Record<string, ClvGroup> = {};
  for (const prop of new Set(scored.map((p) => p.prop_type))) {
    const g = group(scored.filter((p) => p.prop_type === prop));
    if (g) byPropType[prop] = g;
  }
  return {
    scored: scored.length,
    avgClv: scored.length ? sum / scored.length : 0,
    beat: scored.filter((p) => (p.clv as number) > 0).length,
    matched: scored.filter((p) => p.clv === 0).length,
    behind: scored.filter((p) => (p.clv as number) < 0).length,
    bet: group(picks.filter((p) => p.bet_status != null && !p.bet_status.toUpperCase().includes("NO"))),
    noBet: group(picks.filter((p) => p.bet_status != null && p.bet_status.toUpperCase().includes("NO"))),
    byPropType,
  };
}
```

- [ ] **Step 4: Run to verify pass**

Run: `cd dashboard` then `npx vitest run __tests__/clv.test.ts`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/clv.ts dashboard/__tests__/clv.test.ts
git commit -m "feat(clv): summarizeClv — totals, selectivity split, per-prop breakdown"
```

---

### Task 8: `/api/clv` route + CLV tab; open PR-2

**Files:**
- Create: `dashboard/app/api/clv/route.ts`
- Create: `dashboard/components/ClvPanel.tsx`
- Modify: `dashboard/components/ViewToggle.tsx` (add `"clv"`)
- Modify: `dashboard/components/DashboardShell.tsx` (render the panel)

**Interfaces:**
- Consumes: `listPicksForDates` (Task 6), `summarizeClv`/`ClvSummary` (Task 7), `etDateString` from `@/lib/dates`, `fmtPct` from `@/lib/format`.
- Produces: `GET /api/clv?days=N` (default 14, clamped 1–60) → `{ picks: SkillPick[], summary: ClvSummary | null, error?: string }`, always status 200 (degrades like `/api/picks`).

- [ ] **Step 1: Create `dashboard/app/api/clv/route.ts`**

```ts
import { NextResponse } from "next/server";
import { listPicksForDates } from "@/lib/airtableServer";
import { summarizeClv } from "@/lib/clv";
import { etDateString } from "@/lib/dates";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET(req: Request) {
  const raw = Number(new URL(req.url).searchParams.get("days") ?? 14);
  const days = Math.min(60, Math.max(1, Number.isFinite(raw) ? Math.round(raw) : 14));
  const dates = Array.from({ length: days }, (_, i) => etDateString(new Date(Date.now() - i * 86_400_000)));
  try {
    const picks = await listPicksForDates(dates);
    picks.sort((a, b) => (a.game_date < b.game_date ? 1 : -1));
    return NextResponse.json({ picks, summary: summarizeClv(picks) });
  } catch (e) {
    // Degrade like /api/picks: the tab renders a message instead of breaking.
    return NextResponse.json({ picks: [], summary: null, error: String(e) }, { status: 200 });
  }
}
```

- [ ] **Step 2: Create `dashboard/components/ClvPanel.tsx`**

```tsx
"use client";
import { useEffect, useState } from "react";
import type { SkillPick } from "@/lib/airtableServer";
import type { ClvSummary } from "@/lib/clv";
import { fmtPct } from "@/lib/format";

const fmtClv = (v: number | null) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(1)}`;
const clvColor = (v: number | null) =>
  v == null ? "text-neutral-600" : v > 0 ? "text-emerald-400" : v < 0 ? "text-red-400" : "text-neutral-400";

export function ClvPanel() {
  const [picks, setPicks] = useState<SkillPick[]>([]);
  const [summary, setSummary] = useState<ClvSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [days, setDays] = useState(14);

  useEffect(() => {
    fetch(`/api/clv?days=${days}`, { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setPicks(j.picks ?? []); setSummary(j.summary ?? null); setError(j.error ?? null); })
      .catch((e) => setError(String(e)));
  }, [days]);

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-xs uppercase tracking-wide text-neutral-500" title="closing-line value: positive = the market moved toward your pick after you made it">
          CLV — picks vs closing lines
        </span>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs">
          <option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option><option value={60}>60 days</option>
        </select>
      </div>
      {error && <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">CLV failed to load: {error}</div>}

      {summary && summary.scored > 0 ? (
        <>
          <div className="mb-3 grid grid-cols-3 gap-3">
            <Tile label="Avg CLV" value={fmtClv(summary.avgClv)} accent={summary.avgClv > 0 ? "pos" : summary.avgClv < 0 ? "neg" : undefined} />
            <Tile label="Beat rate" value={`${fmtPct(summary.beat / summary.scored)} · ${fmtPct(summary.matched / summary.scored)} · ${fmtPct(summary.behind / summary.scored)}`} sub="beat · matched · behind" />
            <Tile label="Picks scored" value={String(summary.scored)} />
          </div>
          {summary.bet && summary.noBet && (
            <div className="mb-3 rounded border border-neutral-800 bg-neutral-900/50 p-2 text-xs">
              <span className="text-neutral-500">Selectivity: </span>
              BET picks avg CLV <span className={clvColor(summary.bet.avgClv)}>{fmtClv(summary.bet.avgClv)}</span> ({summary.bet.scored})
              {" · "}NO-BET picks <span className={clvColor(summary.noBet.avgClv)}>{fmtClv(summary.noBet.avgClv)}</span> ({summary.noBet.scored})
              <span className="ml-1 text-neutral-600" title="if BET picks beat the close and NO-BETs don't, the skill's selectivity is doing real work">ⓘ</span>
            </div>
          )}
          {Object.keys(summary.byPropType).length > 0 && (
            <div className="mb-3 text-xs text-neutral-500">
              {Object.entries(summary.byPropType).map(([prop, g]) =>
                `${prop}: ${fmtClv(g.avgClv)} (${g.scored})`).join(" · ")}
            </div>
          )}
        </>
      ) : !error && (
        <div className="mb-3 text-neutral-600">No scored picks yet — CLV appears the morning after your first logged picks.</div>
      )}

      <div className="max-h-96 overflow-y-auto">
        {picks.map((p, i) => (
          <div key={i} className="flex items-center justify-between border-b border-neutral-900 py-1">
            <span>
              <span className="mr-2 text-neutral-600">{p.game_date.slice(5)}</span>
              {p.player} {p.prop_type} {p.direction === "under" ? "u" : "o"}{p.line}
              {p.bet_status && <span className={`ml-2 text-[10px] uppercase tracking-wide ${p.bet_status.toUpperCase().includes("NO") ? "text-neutral-600" : "text-emerald-300"}`}>{p.bet_status}</span>}
            </span>
            <span>
              <span className="mr-3 text-neutral-500">{p.line} → {p.closing_line ?? "—"}</span>
              <span className={clvColor(p.clv)}>{fmtClv(p.clv)}</span>
            </span>
          </div>
        ))}
        {picks.length === 0 && !error && <div className="py-4 text-neutral-600">No picks in this window.</div>}
      </div>
    </div>
  );
}

function Tile({ label, value, sub, accent }: { label: string; value: string; sub?: string; accent?: "pos" | "neg" }) {
  const color = accent === "pos" ? "text-emerald-400" : accent === "neg" ? "text-red-400" : "text-neutral-200";
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`text-lg font-medium ${color}`}>{value}</div>
      {sub && <div className="text-[10px] text-neutral-600">{sub}</div>}
    </div>
  );
}
```

- [ ] **Step 3: Wire the tab**

`dashboard/components/ViewToggle.tsx` — extend the type and add the tab:

```ts
export type View = "focus" | "board" | "ledger" | "builder" | "clv";
```

and after `{tab("builder", "Builder")}`:

```tsx
      {tab("clv", "CLV")}
```

`dashboard/components/DashboardShell.tsx` — import `{ ClvPanel }` from `./ClvPanel`, and extend the view ternary (before the `view === "ledger"` branch):

```tsx
      {view === "builder" ? (
        <Builder boardProps={board.props} onSaved={() => { setView("ledger"); void refreshSlips(); }} />
      ) : view === "clv" ? (
        <ClvPanel />
      ) : view === "ledger" ? (
```

- [ ] **Step 4: Full check**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, and `npx next build`
Expected: all tests pass, tsc clean, build clean.

- [ ] **Step 5: Commit + open PR-2**

```bash
git add dashboard/app/api/clv/route.ts dashboard/components/ClvPanel.tsx dashboard/components/ViewToggle.tsx dashboard/components/DashboardShell.tsx
git commit -m "feat(clv): /api/clv route + CLV tab with selectivity row"
git push -u origin feat/clv-tab
gh pr create --title "feat: CLV tab — closing-line results on the dashboard" --body "New /api/clv (windowed picks + summarizeClv) and a compact CLV tab: avg CLV, beat rate, BET vs NO-BET selectivity, per-prop breakdown, recent-picks table. Per docs/superpowers/specs/2026-07-02-the-edge-clv-tracking-design.md."
```

After review: `gh pr merge --merge`.

---

### Task 9: Final verification + deploy (manual gate)

- [ ] **Step 1: Green sweep on `main`**

```bash
git checkout main
git pull
python -m pytest tests/ -q
```

Then `cd dashboard`, `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

- [ ] **Step 2: Confirm the job ran** (from Task 5's trigger, or re-run `gh workflow run clv.yml`)

`gh run list --workflow=clv.yml --limit 1` → `completed success`. In Airtable (or via `/api/clv` after deploy), the Picks table now has the three fields.

- [ ] **Step 3: MANUAL — deploy (needs explicit per-session OK)**

```bash
cd dashboard
npx vercel --prod --yes
```

- [ ] **Step 4: Post-deploy smoke**

- Browser (with Basic Auth): the **CLV** tab renders; with zero picks it shows "No scored picks yet…" — correct for now.
- `/api/clv` behind auth: unauthenticated curl → 401.
- After the first real night of picks + the next 4 am run: the tab shows scored rows with sane `pick line → closing line` values; spot-check one against the DFS app.

---

## Out of scope (per spec)

Sharper scan inputs (sub-project 2), dashboard redesign (sub-project 3), probability-based CLV, per-book snapshot archiving, negative-CLV alerting.
