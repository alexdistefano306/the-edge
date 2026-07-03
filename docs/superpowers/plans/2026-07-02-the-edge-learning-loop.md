# The Edge — Learning Loop Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record the full "why" behind every pick (Edge Type + Key Factors tags + verbatim Reasoning + Blind Projection), automate the pick grading that currently never runs (`grade.yml`), backfill the model's view (Model P(over) / Baseline Lean) via the existing CLV job, and surface it all in an Eval tab with a review-due banner at 25 decided picks per model version.

**Architecture:** Extends the shipped CLV machinery in place: `edge/clv_fields.py` provisions six more Picks fields; `edge/clv.py`'s `closing_lines`/`clv_for_pick` carry and write the model backfill in the same nightly patch; a new `grade.yml` runs the existing `edge/grade_run_cli.py`. The skill bumps to v3.1 (logs 4 new fields **by field name** — no field-ID chicken-and-egg). Dashboard gets `listAllPicks` + pure `lib/eval.ts` + `/api/eval` + an Eval tab, all following the CLV tab's patterns.

**Tech Stack:** Python 3.12 / pytest / pyairtable / requests · TypeScript 5.5 / Next.js 14 / Vitest · Airtable Metadata API · GitHub Actions · Vercel Blob.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-02-the-edge-learning-loop-design.md`. Base `appZnLemex9T5mqfj`, Picks table `tblOW46BXyD7XyNlF`.
- New field names/types (exact): `Edge Type` (singleSelect: Structural/Situational/Statistical/Market/Other), `Key Factors` (multipleSelects, the 12-item vocabulary below), `Reasoning` (multilineText), `Blind Projection` (number precision 2), `Model P(over)` (number precision 2), `Baseline Lean` (singleSelect: Over/Under).
- **Key Factors vocabulary (exactly 12, never rename):** `platoon`, `park`, `weather`, `opp-pitcher`, `opp-lineup-k`, `recent-form`, `lineup-spot`, `rest-workload`, `bullpen`, `market-signal`, `injury-news`, `umpire`.
- Backfill values come from the **closing** snapshot; snapshot `lean` value `"lean"` (neutral) → `Baseline Lean` left unwritten.
- `REVIEW_SAMPLE = 25` decided picks per Model Version triggers the review banner. Decided = Result Win or Loss (Push excluded).
- Fill-empty-only sentinel stays `{Closing Captured At}=''` (unchanged from CLV).
- The live skill is an uploaded Claude Desktop artifact: after the repo edit, rebuild `the-edge.skill` with **Python zipfile** (PowerShell Compress-Archive writes backslash paths — PR #18 lesson) and the **user uploads it** and confirms the v3.1 banner.
- Merge ≠ live: prod deploy is `cd dashboard && npx vercel --prod --yes`, explicit per-session OK, final task only.
- Commands from repo root; Windows shell (`cd dashboard` then command). Tests: `python -m pytest tests/ -q` · `npx vitest run` · `npx tsc --noEmit`.
- Conventional commits, no `Co-Authored-By`. PR-1 = Tasks 1–4 (`feat/learning-loop-data`), PR-2 = Task 5 (`feat/skill-v3-1`), PR-3 = Tasks 6–8 (`feat/eval-tab`), Task 9 = verify + deploy.

---

### Task 1: Provision the six provenance fields

**Files:**
- Modify: `edge/clv_fields.py`
- Test: `tests/test_clv.py` (append)

**Interfaces:**
- Produces: `KEY_FACTORS: list[str]` (the 12-item vocabulary) and `PROVENANCE_FIELDS: list[dict]` in `edge/clv_fields.py`; `ensure_clv_fields(...)` now provisions `CLV_FIELDS + PROVENANCE_FIELDS` (same idempotent read-schema-then-create-missing behavior, same 403 RuntimeError path).

- [ ] **Step 1: Create the PR-1 branch**

```bash
git checkout main
git pull
git checkout -b feat/learning-loop-data
```

- [ ] **Step 2: Write the failing tests** (append to `tests/test_clv.py`; `FakeHttp`/`_Resp` already exist there from the CLV build)

```python
from edge.clv_fields import PROVENANCE_FIELDS, KEY_FACTORS


def test_provenance_field_specs_match_the_contract():
    by_name = {f["name"]: f for f in PROVENANCE_FIELDS}
    assert set(by_name) == {"Edge Type", "Key Factors", "Reasoning",
                            "Blind Projection", "Model P(over)", "Baseline Lean"}
    assert by_name["Edge Type"]["type"] == "singleSelect"
    assert [c["name"] for c in by_name["Edge Type"]["options"]["choices"]] == \
        ["Structural", "Situational", "Statistical", "Market", "Other"]
    assert by_name["Key Factors"]["type"] == "multipleSelects"
    assert [c["name"] for c in by_name["Key Factors"]["options"]["choices"]] == KEY_FACTORS
    assert len(KEY_FACTORS) == 12
    assert by_name["Reasoning"]["type"] == "multilineText"
    assert by_name["Blind Projection"] == {"name": "Blind Projection", "type": "number",
                                           "options": {"precision": 2}}
    assert by_name["Baseline Lean"]["options"]["choices"] == [{"name": "Over"}, {"name": "Under"}]


def test_ensure_creates_missing_provenance_fields_too():
    # All 3 CLV fields exist; all 6 provenance fields are missing -> exactly 6 creates.
    http = FakeHttp(existing_fields=["Closing Line", "CLV", "Closing Captured At"])
    created = ensure_clv_fields("key", "appZnLemex9T5mqfj", "tblOW46BXyD7XyNlF", http=http)
    assert created == ["Edge Type", "Key Factors", "Reasoning",
                       "Blind Projection", "Model P(over)", "Baseline Lean"]
```

- [ ] **Step 3: Run to verify failure**

Run: `python -m pytest tests/test_clv.py -q`
Expected: FAIL — `ImportError: cannot import name 'PROVENANCE_FIELDS'`.

- [ ] **Step 4: Implement in `edge/clv_fields.py`**

Update the module docstring's first line to: `"""Self-provision the CLV + learning-loop provenance fields on the Picks table via Airtable's Metadata API.` (rest unchanged). After the `CLV_FIELDS` list, add:

```python
# Fixed Key Factors vocabulary. NEVER rename an existing tag — renames orphan every
# already-logged pick and break slice history. Add tags only when a new data ingestor
# lands (additions are safe).
KEY_FACTORS = ["platoon", "park", "weather", "opp-pitcher", "opp-lineup-k", "recent-form",
               "lineup-spot", "rest-workload", "bullpen", "market-signal", "injury-news",
               "umpire"]

# Learning-loop provenance (spec 2026-07-02-the-edge-learning-loop-design.md).
# First four are written by the skill at pick time; last two are backfilled nightly.
PROVENANCE_FIELDS = [
    {"name": "Edge Type", "type": "singleSelect",
     "options": {"choices": [{"name": n} for n in
                 ["Structural", "Situational", "Statistical", "Market", "Other"]]}},
    {"name": "Key Factors", "type": "multipleSelects",
     "options": {"choices": [{"name": n} for n in KEY_FACTORS]}},
    {"name": "Reasoning", "type": "multilineText"},
    {"name": "Blind Projection", "type": "number", "options": {"precision": 2}},
    {"name": "Model P(over)", "type": "number", "options": {"precision": 2}},
    {"name": "Baseline Lean", "type": "singleSelect",
     "options": {"choices": [{"name": "Over"}, {"name": "Under"}]}},
]
```

In `ensure_clv_fields`, change the loop line `for spec in CLV_FIELDS:` to:

```python
    for spec in CLV_FIELDS + PROVENANCE_FIELDS:
```

and update the 403 message's field list clause to end: `"or create the fields via the Airtable MCP/UI (see CLV_FIELDS + PROVENANCE_FIELDS in edge/clv_fields.py)")`.

- [ ] **Step 5: Run to verify pass**

Run: `python -m pytest tests/test_clv.py -q`
Expected: two EXISTING tests now fail and must be updated to the new field roster (the new behavior is the spec):
- `test_ensure_clv_fields_noop_when_all_exist`: set its `existing_fields` to `["Closing Line", "CLV", "Closing Captured At", "Edge Type", "Key Factors", "Reasoning", "Blind Projection", "Model P(over)", "Baseline Lean"]` so it stays the all-exist no-op case.
- `test_ensure_clv_fields_creates_only_missing` (fake has only `["Player", "CLV"]`): its expected `created` list becomes `["Closing Line", "Closing Captured At", "Edge Type", "Key Factors", "Reasoning", "Blind Projection", "Model P(over)", "Baseline Lean"]` and the posted-names set assertion gains the six new names.

Then: ALL PASS.

- [ ] **Step 6: Commit**

```bash
git add edge/clv_fields.py tests/test_clv.py
git commit -m "feat(loop): provision Edge Type / Key Factors / Reasoning / Blind Projection / Model P(over) / Baseline Lean"
```

---

### Task 2: Model backfill riding the CLV patch

**Files:**
- Modify: `edge/clv.py` (`closing_lines`, `clv_for_pick`)
- Test: `tests/test_clv.py` (append + update fixtures)

**Interfaces:**
- Consumes: snapshot props already carry `prob_over` and `lean` (written by `scripts/publish-blob.mjs` since the scan archive began).
- Produces: `closing_lines` entries gain optional `prob_over` / `lean` keys; `clv_for_pick`'s patch gains `Model P(over)` (rounded 2dp) and `Baseline Lean` ("Over"/"Under") when derivable — omitted otherwise. Same single nightly write, same sentinel.

- [ ] **Step 1: Write the failing tests** (append to `tests/test_clv.py`; also extend the existing `SNAP2` fixture's Gausman entry with `"prob_over": 0.64, "lean": "OVER"` and leave `SNAP1` entries without those keys)

```python
def test_closing_lines_carries_model_view_when_present():
    closing = closing_lines([SNAP1, SNAP2])
    assert closing["kevin gausman|strikeouts"]["prob_over"] == 0.64
    assert closing["kevin gausman|strikeouts"]["lean"] == "OVER"
    assert "prob_over" not in closing["riley greene|total bases"]   # SNAP1 had no model keys


def test_clv_patch_includes_model_backfill():
    patch = clv_for_pick(_pick("Over", 6.5), closing_lines([SNAP1, SNAP2]))
    assert patch["Model P(over)"] == 0.64
    assert patch["Baseline Lean"] == "Over"


def test_clv_patch_omits_model_keys_when_snapshot_lacks_them():
    patch = clv_for_pick(_pick("Over", 1.0, player="Riley Greene", prop="Total Bases"),
                         closing_lines([SNAP1, SNAP2]))
    assert "Model P(over)" not in patch
    assert "Baseline Lean" not in patch


def test_neutral_lean_is_not_written():
    snap = {"captured_at": "t", "props": [{"player": "A", "prop_type": "Hits",
                                           "line": 1.5, "prob_over": 0.51, "lean": "lean"}]}
    patch = clv_for_pick(_pick("Over", 1.5, player="A", prop="Hits"), closing_lines([snap]))
    assert patch["Model P(over)"] == 0.51
    assert "Baseline Lean" not in patch    # neutral "lean" -> field left blank per spec
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_clv.py -q`
Expected: the four new tests FAIL (`KeyError: 'prob_over'` etc.).

- [ ] **Step 3: Implement in `edge/clv.py`**

Replace the body of the inner loop in `closing_lines` (the `closing[pick_key(...)] = {...}` statement) with:

```python
            entry = {"line": float(p["line"]), "captured_at": at}
            if p.get("prob_over") is not None:
                entry["prob_over"] = float(p["prob_over"])
            if p.get("lean"):
                entry["lean"] = str(p["lean"])
            closing[pick_key(p["player"], p["prop_type"])] = entry
```

and update its docstring first line to: `"""Snapshot dicts (chronological order) -> {key: {line, captured_at[, prob_over, lean]}}`.

In `clv_for_pick`, replace the final `return {...}` with:

```python
    patch = {"Closing Line": close, "CLV": round(clv, 1), "Closing Captured At": hit["captured_at"]}
    # Model backfill (learning loop): what OUR model believed at the close — one
    # consistent convention, zero extra downloads. Neutral "lean" writes nothing.
    if hit.get("prob_over") is not None:
        patch["Model P(over)"] = round(hit["prob_over"], 2)
    lean = str(hit.get("lean") or "").upper()
    if lean in ("OVER", "UNDER"):
        patch["Baseline Lean"] = lean.capitalize()
    return patch
```

- [ ] **Step 4: Run to verify pass**

Run: `python -m pytest tests/test_clv.py -q`
Expected: ALL PASS (the existing `test_clv_positive_when_over_line_rises` asserts patch equality with `==` — since SNAP2's Gausman now has model keys, update its expected dict to include `"Model P(over)": 0.64, "Baseline Lean": "Over"`).

- [ ] **Step 5: Commit**

```bash
git add edge/clv.py tests/test_clv.py
git commit -m "feat(loop): backfill Model P(over) + Baseline Lean in the nightly CLV patch"
```

---

### Task 3: `grade.yml` (the missing grader) + snapshot enrichment

**Files:**
- Create: `.github/workflows/grade.yml`
- Modify: `scripts/publish-blob.mjs`

**Interfaces:**
- Consumes: existing `python -m edge.grade_run_cli` (grades Pending picks: Result + Actual Value; retries rows whose box score isn't posted). Existing snapshot mapper in `publish-blob.mjs`.
- Produces: snapshots gain, **for in-focus props only**, `mu` (number|null) and `inputs` (the factor dict) — raw material for future predictor analysis; non-focus entries are unchanged (slim).

- [ ] **Step 1: Create `.github/workflows/grade.yml`**

```yaml
name: grade

# Grade pending PICKS (not slips — settle.yml does those) from MLB box scores:
# fills Result (Win/Loss/Push) + Actual Value on each Airtable pick row. This is the
# learning loop's unblock: calibration, the Eval tab, and the review ritual all read
# decided picks, and until this workflow existed grading was manual and never ran.
# A pick whose box score isn't posted yet stays Pending and is retried next run.

on:
  schedule:
    # UTC; mirrors settle.yml. ET games end late; sweep after midnight ET and mop up
    # mid-morning.
    - cron: "0 4 * * *"    # ~12am ET
    - cron: "0 6 * * *"    # ~2am ET
    - cron: "0 13 * * *"   # ~9am ET
  workflow_dispatch: {}    # manual run

concurrency:
  group: edge-grade
  cancel-in-progress: false

jobs:
  grade:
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

      - name: Grade pending picks
        env:
          AIRTABLE_API_KEY: ${{ secrets.AIRTABLE_API_KEY }}
        run: python -m edge.grade_run_cli
```

- [ ] **Step 2: Enrich the snapshot in `scripts/publish-blob.mjs`**

Replace the `props: board.props.map(...)` block with:

```js
  props: board.props.map((p) => ({
    id: p.id,
    player: p.player,
    prop_type: p.prop_type,
    line: p.line,
    book: p.book,
    lean: p.projection ? p.projection.lean : null,
    prob_over: p.projection ? p.projection.prob_over : null,
    // Focus props carry their numeric factors — the raw material for future
    // predictor analysis (learning loop). Non-focus entries stay slim.
    ...(p.in_focus ? { mu: p.projection ? p.projection.mu : null, inputs: p.inputs } : {}),
  })),
```

- [ ] **Step 3: Sanity checks + commit**

Run: `python -m pytest tests/ -q` — ALL PASS.
Run: `node --check scripts/publish-blob.mjs` — no syntax errors.

```bash
git add .github/workflows/grade.yml scripts/publish-blob.mjs
git commit -m "feat(loop): nightly pick grading workflow + factor-enriched focus snapshots"
```

---

### Task 4: Open PR-1, provision live, prove the pipes

- [ ] **Step 1: Push + PR**

```bash
git push -u origin feat/learning-loop-data
gh pr create --title "feat: learning loop — grading workflow, provenance fields, model backfill" --body "grade.yml (picks finally auto-grade); 6 provenance fields self-provision; CLV patch now backfills Model P(over) + Baseline Lean; focus snapshots carry mu + factor inputs. Per docs/superpowers/specs/2026-07-02-the-edge-learning-loop-design.md."
```

After review: `gh pr merge --merge`.

- [ ] **Step 2: Provision the fields + prove grading, live**

```bash
gh workflow run clv.yml
gh workflow run grade.yml
```

Wait ~2 minutes, then `gh run list --limit 4`. Both runs `completed success`. In the clv run's log (`gh run view --log`): `Provisioned Picks fields: Edge Type, Key Factors, Reasoning, Blind Projection, Model P(over), Baseline Lean` (first run only). The grade run prints its `graded/skipped` summary (0/0 is correct with no pending picks). **If clv failed with the PAT-scope RuntimeError:** create the six fields via the Airtable MCP/UI per the specs in `edge/clv_fields.py`, then re-run.

---

### Task 5: Skill v3.1 — log the "why" (PR-2 + manual upload)

**Files:**
- Modify: `the-edge-SKILL-v3.0.md` (filename stays — only internal version fields bump)
- Regenerate: `the-edge.skill`

**Interfaces:**
- Produces: the live skill logs 4 new REQUIRED fields on every pick, **by field name** (Airtable accepts names or IDs in the same request — no field-ID lookup needed).

- [ ] **Step 1: Branch**

```bash
git checkout main
git pull
git checkout -b feat/skill-v3-1
```

- [ ] **Step 2: Edit `the-edge-SKILL-v3.0.md`** — seven find-by-content edits (read the file first; line numbers drift):

1. Frontmatter: `version: "3.0.1"` → `version: "3.1.0"`; `last_updated: July 2026 (v3.0.1 — blind export hardened)` → `last_updated: July 2026 (v3.1 — structured provenance logging)`.
2. Header (`## AI Sports Reasoning System | v3.0.1`) → `| v3.1`.
3. The Workflow-1 logging step (`6. Log every pick to Airtable ... **Model Version = v3.0**.`) → change the ending to `**Model Version = v3.1**, and the four v3.1 provenance fields (Edge Type, Key Factors, Reasoning, Blind Projection — see the logging contract; ALL FOUR ARE REQUIRED ON EVERY PICK, including NO BETs).`
4. Field ID table: change the `Model Version` row's Notes to `Always "v3.1" from this version forward`, then append these rows to the table (Field ID column says `(by name)` — these fields were provisioned programmatically; log them by field NAME in the same records call, which Airtable accepts alongside IDs):

```markdown
| Edge Type | (by name) | singleSelect | REQUIRED. The primary edge bucket from Step 5: Structural / Situational / Statistical / Market / Other. |
| Key Factors | (by name) | multipleSelects | REQUIRED. 2–4 tags, ONLY from this fixed vocabulary (never invent new tags): `platoon`, `park`, `weather`, `opp-pitcher`, `opp-lineup-k`, `recent-form`, `lineup-spot`, `rest-workload`, `bullpen`, `market-signal`, `injury-news`, `umpire`. |
| Reasoning | (by name) | multilineText | REQUIRED. The pick's full reasoning card VERBATIM — projection logic, factors weighed, what was dismissed, risk flags. This is the post-mortem record; do not summarize. |
| Blind Projection | (by name) | number | REQUIRED. Your frozen Step-1 numeric projection of the stat, recorded EXACTLY as it stood BEFORE the line reveal (e.g. 7.2). Never adjust it after seeing the line. |
| Model P(over) | (by name) | number | NEVER write — backfilled nightly by the CLV job. |
| Baseline Lean | (by name) | singleSelect | NEVER write — backfilled nightly by the CLV job. |
```

5. In the logging example's `fields: {...}` object, add before the closing brace:

```
    "Edge Type": "Structural",
    "Key Factors": ["opp-pitcher", "recent-form"],
    "Reasoning": "<the full reasoning card for this pick, verbatim — all steps>",
    "Blind Projection": 29.1,
```

6. Changelog section — append:

```markdown
v3.1 — structured provenance: every pick now logs Edge Type (primary bucket), Key Factors (2–4 tags from a fixed 12-item vocabulary), the full Reasoning card verbatim, and the frozen pre-reveal Blind Projection. All four are REQUIRED on every logged pick including NO BETs — the learning loop's Eval tab slices results by these fields and tracks logging completeness, so a skipped field is a visible defect. Model P(over) and Baseline Lean are backfilled nightly by the pipeline; never write them. Model Version = v3.1.
```

7. Footer lines (`*The Edge | v3.0.1 | July 2026*` and the line under it) → `*The Edge | v3.1 | July 2026*` and `*v3.1 reasons blind, reveals the line at the verdict, and logs its full reasoning for the learning loop*`.

- [ ] **Step 3: Rebuild the bundle (Python zipfile — NOT Compress-Archive, per PR #18)**

```bash
python -c "import zipfile; z=zipfile.ZipFile('the-edge.skill','w',zipfile.ZIP_DEFLATED); z.write('the-edge-SKILL-v3.0.md','the-edge/SKILL.md'); z.close(); print(zipfile.ZipFile('the-edge.skill').namelist())"
```

Expected output: `['the-edge/SKILL.md']`.

- [ ] **Step 4: Commit + PR-2**

```bash
git add the-edge-SKILL-v3.0.md the-edge.skill
git commit -m "feat(skill): v3.1 — required provenance logging (Edge Type, Key Factors, Reasoning, Blind Projection)"
git push -u origin feat/skill-v3-1
gh pr create --title "feat(skill): v3.1 structured provenance logging" --body "Four new REQUIRED pick-log fields by field name; Model Version = v3.1; backfilled fields marked never-write. Bundle rebuilt with Python zipfile."
```

After review: `gh pr merge --merge`.

- [ ] **Step 5: MANUAL (user): upload `the-edge.skill` via Claude Desktop's skill UI**, run `/the-edge`, confirm the banner says **v3.1**. The live skill does not change until this is done.

---

### Task 6: Dashboard — provenance fields on `SkillPick` + `listAllPicks` (PR-3)

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (`SkillPick`, `fieldsToPick`, new `listAllPicks`)
- Test: `dashboard/__tests__/picksServer.test.ts` (append)

**Interfaces:**
- Produces: `SkillPick` gains `edge_type: string | null; key_factors: string[]; blind_projection: number | null; model_p_over: number | null; baseline_lean: string | null; actual_value: number | null; model_version: string | null;` (numbers preserve 0; `Reasoning` is deliberately NOT mapped — the Eval summary doesn't need blobs in the payload). `listAllPicks(o?) -> Promise<SkillPick[]>` — full-table offset pagination, no filter (the table is small: ~15 picks/night).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/eval-tab
```

Append to `dashboard/__tests__/picksServer.test.ts` (reuse its `env` fixture):

```ts
  it("fieldsToPick maps the provenance fields (arrays, zeros, absences)", () => {
    const p = fieldsToPick({ fields: { Player: "A", "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Game Date": "2026-07-02", "Edge Type": "Structural",
      "Key Factors": ["platoon", "park"], "Blind Projection": 1.8, "Model P(over)": 0.5,
      "Baseline Lean": "Over", "Actual Value": 0, "Model Version": "v3.1" } });
    expect(p.edge_type).toBe("Structural");
    expect(p.key_factors).toEqual(["platoon", "park"]);
    expect(p.blind_projection).toBe(1.8);
    expect(p.model_p_over).toBe(0.5);
    expect(p.baseline_lean).toBe("Over");
    expect(p.actual_value).toBe(0);              // zero is real data
    expect(p.model_version).toBe("v3.1");
  });
  it("fieldsToPick defaults provenance fields when absent", () => {
    const p = fieldsToPick({ fields: { Player: "A", "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Game Date": "2026-07-02" } });
    expect(p.edge_type).toBeNull();
    expect(p.key_factors).toEqual([]);
    expect(p.blind_projection).toBeNull();
    expect(p.model_p_over).toBeNull();
    expect(p.baseline_lean).toBeNull();
    expect(p.actual_value).toBeNull();
    expect(p.model_version).toBeNull();
  });
  it("listAllPicks pages through the whole table with no filter", async () => {
    const rec = (player: string) => ({ fields: { Player: player, "Prop Type": "Hits",
      Line: 1.5, Direction: "Over", "Game Date": "2026-07-01" } });
    const pages = [{ records: [rec("A")], offset: "c1" }, { records: [rec("B")] }];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const picks = await listAllPicks({ fetchImpl, env });
    expect(picks).toHaveLength(2);
    expect(urls[0]).not.toContain("filterByFormula");
    expect(urls[1]).toContain("offset=c1");
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/picksServer.test.ts`
Expected: FAIL — `edge_type` undefined; `listAllPicks` not exported.

- [ ] **Step 3: Implement in `dashboard/lib/airtableServer.ts`**

Extend `SkillPick` (after `clv`):

```ts
  edge_type: string | null;         // skill's primary edge bucket (v3.1+)
  key_factors: string[];            // fixed-vocabulary tags (v3.1+)
  blind_projection: number | null;  // skill's frozen pre-reveal stat estimate
  model_p_over: number | null;      // backfilled: model's P(over) at the close
  baseline_lean: string | null;     // backfilled: model's Over/Under at the close
  actual_value: number | null;      // from grading; 0 is real data
  model_version: string | null;
```

Add a tiny module-level helper above `fieldsToPick` and use it for the numeric mappings:

```ts
const numOrNull = (v: unknown): number | null => (v === undefined || v === null ? null : Number(v));
```

In `fieldsToPick`, add before the closing brace of the returned object:

```ts
    edge_type: f["Edge Type"] != null ? String(f["Edge Type"]) : null,
    key_factors: Array.isArray(f["Key Factors"]) ? (f["Key Factors"] as unknown[]).map(String) : [],
    blind_projection: numOrNull(f["Blind Projection"]),
    model_p_over: numOrNull(f["Model P(over)"]),
    baseline_lean: f["Baseline Lean"] != null ? String(f["Baseline Lean"]) : null,
    actual_value: numOrNull(f["Actual Value"]),
    model_version: f["Model Version"] != null ? String(f["Model Version"]) : null,
```

Add after `listPicksForDates`:

```ts
/** Every pick in the table (offset pagination, no filter). The Eval tab needs lifetime
 * history and the table is small (~15 picks/night), so a windowed formula isn't worth
 * its complexity. */
export async function listAllPicks(
  o: { fetchImpl?: typeof fetch; env?: PicksEnv } = {},
): Promise<SkillPick[]> {
  const e = cfgPicks(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const out: SkillPick[] = [];
  let offset: string | undefined;
  do {
    const url = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${e.AIRTABLE_PICKS_TABLE_ID}`
      + `?pageSize=100` + (offset ? `&offset=${encodeURIComponent(offset)}` : "");
    const res = await fetchImpl(url, { method: "GET", headers: { Authorization: `Bearer ${e.AIRTABLE_API_KEY}` } });
    if (!res.ok) throw new Error(`airtable ${res.status}`);
    const data = await res.json() as { records?: { fields: Record<string, unknown> }[]; offset?: string };
    out.push(...(data.records ?? []).map(fieldsToPick));
    offset = data.offset;
  } while (offset);
  return out;
}
```

- [ ] **Step 4: Run + fix literal constructors**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: tsc flags every `SkillPick` object literal in tests (`slipBuilder.test.ts`'s `pick` helper, `clv.test.ts`'s `pk` helper) — add `edge_type: null, key_factors: [], blind_projection: null, model_p_over: null, baseline_lean: null, actual_value: null, model_version: null,` to each. Then ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/airtableServer.ts dashboard/__tests__/picksServer.test.ts dashboard/__tests__/slipBuilder.test.ts dashboard/__tests__/clv.test.ts
git commit -m "feat(eval): provenance fields on SkillPick + listAllPicks"
```

---

### Task 7: `lib/eval.ts` — the Eval summary math

**Files:**
- Create: `dashboard/lib/eval.ts`
- Test: `dashboard/__tests__/eval.test.ts`

**Interfaces:**
- Consumes: `SkillPick` (Task 6 shape).
- Produces:

```ts
export const REVIEW_SAMPLE = 25;
export interface EvalGroup { decided: number; wins: number; hitRate: number; avgClv: number | null; }
export interface EvalSummary {
  totalPicks: number; decided: number; hitRate: number;
  byConfidence: Record<string, EvalGroup>;   // "60s", "70s", ...
  byEdgeType: Record<string, EvalGroup>;
  byFactor: Record<string, EvalGroup>;
  byPropType: Record<string, EvalGroup>;
  skillModel: { compared: number; agreeRate: number; disagreements: number;
                skillRightOnDisagree: number } | null;
  baselineCorrectRate: number | null;        // share of decided baseline calls that won
  blindMae: number | null; blindMaeCount: number;
  completeness: { pct: number; total: number; missing: Record<string, number> } | null;
  currentVersion: string | null; decidedCurrentVersion: number; reviewDue: boolean;
  smallSample: boolean;                      // decided < REVIEW_SAMPLE
}
export function summarizeEval(picks: SkillPick[]): EvalSummary;
```

Semantics: decided = Result "Win"/"Loss" (Push excluded). `avgClv` = mean of non-null `clv` within the group's decided picks (null if none). Model lean = `model_p_over >= 0.5 ? "over" : "under"`. `completeness` covers only picks with `model_version >= "v3.1"` (string compare — fine until a hypothetical v3.10; noted in code) and checks the four skill-written fields; null when no v3.1+ picks exist. `currentVersion` = `model_version` of the last pick in input order with one non-null (callers pass game_date-ascending or any order — use the pick with the lexicographically greatest `game_date` that has a version).

- [ ] **Step 1: Write the failing tests**

Create `dashboard/__tests__/eval.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { summarizeEval, REVIEW_SAMPLE } from "@/lib/eval";
import type { SkillPick } from "@/lib/airtableServer";

function pk(o: Partial<SkillPick>): SkillPick {
  return { player: "A", prop_type: "Strikeouts", line: 6.5, direction: "over",
    confidence: 65, team: null, opponent: null, game_date: "2026-07-02",
    result: "Pending", bet_status: "BET", closing_line: null, clv: null,
    edge_type: null, key_factors: [], blind_projection: null, model_p_over: null,
    baseline_lean: null, actual_value: null, model_version: "v3.1", ...o };
}

describe("summarizeEval", () => {
  it("decided excludes Push and Pending; hit rate over decided only", () => {
    const s = summarizeEval([pk({ result: "Win" }), pk({ result: "Loss" }),
                             pk({ result: "Push" }), pk({ result: "Pending" })]);
    expect(s.totalPicks).toBe(4);
    expect(s.decided).toBe(2);
    expect(s.hitRate).toBeCloseTo(0.5, 6);
    expect(s.smallSample).toBe(true);
  });
  it("slices by confidence decade, edge type, factor tag, prop type — with avg CLV", () => {
    const s = summarizeEval([
      pk({ result: "Win", confidence: 68, edge_type: "Structural", key_factors: ["platoon", "park"], clv: 0.5 }),
      pk({ result: "Loss", confidence: 61, edge_type: "Structural", key_factors: ["platoon"], clv: -0.5 }),
      pk({ result: "Win", confidence: 72, edge_type: "Situational", key_factors: ["weather"], prop_type: "Hits", clv: null }),
    ]);
    expect(s.byConfidence["60s"].decided).toBe(2);
    expect(s.byConfidence["60s"].hitRate).toBeCloseTo(0.5, 6);
    expect(s.byEdgeType["Structural"].avgClv).toBeCloseTo(0, 6);
    expect(s.byFactor["platoon"].decided).toBe(2);
    expect(s.byFactor["park"].wins).toBe(1);
    expect(s.byPropType["Hits"].hitRate).toBeCloseTo(1, 6);
    expect(s.byPropType["Hits"].avgClv).toBeNull();     // no scored CLV in that group
  });
  it("skill-vs-model: agreement rate and who wins disagreements", () => {
    const s = summarizeEval([
      pk({ result: "Win", direction: "over", model_p_over: 0.6 }),    // agree
      pk({ result: "Win", direction: "under", model_p_over: 0.6 }),   // disagree, skill right
      pk({ result: "Loss", direction: "under", model_p_over: 0.7 }),  // disagree, model right
      pk({ result: "Win", direction: "over", model_p_over: null }),   // not comparable
    ]);
    expect(s.skillModel!.compared).toBe(3);
    expect(s.skillModel!.agreeRate).toBeCloseTo(1 / 3, 6);
    expect(s.skillModel!.disagreements).toBe(2);
    expect(s.skillModel!.skillRightOnDisagree).toBe(1);
  });
  it("baseline correct rate and blind-projection MAE", () => {
    const s = summarizeEval([
      pk({ result: "Win", direction: "over", baseline_lean: "Over",
           blind_projection: 7.0, actual_value: 8 }),                  // baseline right; |7-8|=1
      pk({ result: "Loss", direction: "over", baseline_lean: "Over",
           blind_projection: 6.0, actual_value: 5 }),                  // baseline wrong; |6-5|=1
    ]);
    expect(s.baselineCorrectRate).toBeCloseTo(0.5, 6);
    expect(s.blindMae).toBeCloseTo(1.0, 6);
    expect(s.blindMaeCount).toBe(2);
  });
  it("completeness covers v3.1+ picks only and counts per-field misses", () => {
    const s = summarizeEval([
      pk({ edge_type: "Structural", key_factors: ["park"], blind_projection: 7,
           model_version: "v3.1" }),                                    // complete
      pk({ model_version: "v3.0" }),                                    // pre-contract: excluded
      pk({ edge_type: null, key_factors: [], blind_projection: null, model_version: "v3.1" }),
    ]);
    expect(s.completeness!.total).toBe(2);
    expect(s.completeness!.missing["Edge Type"]).toBe(1);
    expect(s.completeness!.missing["Key Factors"]).toBe(1);
    expect(s.completeness!.missing["Blind Projection"]).toBe(1);
  });
  it("review banner fires at REVIEW_SAMPLE decided picks on the current version", () => {
    const old = Array.from({ length: 30 }, () => pk({ result: "Win", model_version: "v3.0", game_date: "2026-06-01" }));
    const cur = Array.from({ length: REVIEW_SAMPLE }, () => pk({ result: "Loss", model_version: "v3.1", game_date: "2026-07-02" }));
    const s = summarizeEval([...old, ...cur]);
    expect(s.currentVersion).toBe("v3.1");
    expect(s.decidedCurrentVersion).toBe(REVIEW_SAMPLE);
    expect(s.reviewDue).toBe(true);
    expect(summarizeEval([...old, ...cur.slice(1)]).reviewDue).toBe(false);
  });
});
```

Note on the completeness test: `Reasoning` is not mapped onto `SkillPick` (blobs stay out of the payload), so completeness checks the three mapped skill fields — `Edge Type`, `Key Factors`, `Blind Projection` — and that's the intended behavior (update the spec expectation to three, not four; `Reasoning` completeness is visible in Airtable itself).

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/eval.test.ts`
Expected: FAIL — module `@/lib/eval` not found.

- [ ] **Step 3: Implement `dashboard/lib/eval.ts`**

```ts
import type { SkillPick } from "./airtableServer";

export const REVIEW_SAMPLE = 25;

export interface EvalGroup { decided: number; wins: number; hitRate: number; avgClv: number | null; }

export interface EvalSummary {
  totalPicks: number; decided: number; hitRate: number;
  byConfidence: Record<string, EvalGroup>;
  byEdgeType: Record<string, EvalGroup>;
  byFactor: Record<string, EvalGroup>;
  byPropType: Record<string, EvalGroup>;
  skillModel: { compared: number; agreeRate: number; disagreements: number;
                skillRightOnDisagree: number } | null;
  baselineCorrectRate: number | null;
  blindMae: number | null; blindMaeCount: number;
  completeness: { pct: number; total: number; missing: Record<string, number> } | null;
  currentVersion: string | null; decidedCurrentVersion: number; reviewDue: boolean;
  smallSample: boolean;
}

const isDecided = (p: SkillPick) => p.result === "Win" || p.result === "Loss";

function group(picks: SkillPick[]): EvalGroup {
  const decided = picks.filter(isDecided);
  const wins = decided.filter((p) => p.result === "Win").length;
  const clvs = decided.filter((p) => p.clv != null).map((p) => p.clv as number);
  return {
    decided: decided.length, wins,
    hitRate: decided.length ? wins / decided.length : 0,
    avgClv: clvs.length ? clvs.reduce((a, b) => a + b, 0) / clvs.length : null,
  };
}

function sliceBy(picks: SkillPick[], keysOf: (p: SkillPick) => string[]): Record<string, EvalGroup> {
  const out: Record<string, EvalGroup> = {};
  const keys = new Set(picks.flatMap(keysOf));
  for (const k of keys) out[k] = group(picks.filter((p) => keysOf(p).includes(k)));
  return out;
}

/** The learning loop's read surface. Decided = Win/Loss (Push excluded, matching
 * edge/calibrate.py). Completeness covers v3.1+ picks only — earlier picks predate the
 * provenance contract and would read as missing forever. (String version compare; fine
 * until a hypothetical v3.10.) */
export function summarizeEval(picks: SkillPick[]): EvalSummary {
  const decided = picks.filter(isDecided);
  const wins = decided.filter((p) => p.result === "Win").length;

  const modelable = decided.filter((p) => p.model_p_over != null);
  const agrees = modelable.filter(
    (p) => (p.model_p_over as number) >= 0.5 === (p.direction === "over"));
  const disagrees = modelable.filter(
    (p) => (p.model_p_over as number) >= 0.5 !== (p.direction === "over"));

  const baselined = decided.filter((p) => p.baseline_lean != null);
  const baselineRight = baselined.filter((p) => {
    const winningSide = p.result === "Win" ? p.direction : p.direction === "over" ? "under" : "over";
    return (p.baseline_lean as string).toLowerCase() === winningSide;
  });

  const blind = decided.filter((p) => p.blind_projection != null && p.actual_value != null);
  const blindMae = blind.length
    ? blind.reduce((a, p) => a + Math.abs((p.blind_projection as number) - (p.actual_value as number)), 0) / blind.length
    : null;

  const v31 = picks.filter((p) => p.model_version != null && p.model_version >= "v3.1");
  const missing: Record<string, number> = {
    "Edge Type": v31.filter((p) => p.edge_type == null).length,
    "Key Factors": v31.filter((p) => p.key_factors.length === 0).length,
    "Blind Projection": v31.filter((p) => p.blind_projection == null).length,
  };
  const missingTotal = Object.values(missing).reduce((a, b) => a + b, 0);

  const versioned = picks.filter((p) => p.model_version != null);
  const currentVersion = versioned.length
    ? versioned.reduce((a, b) => (a.game_date >= b.game_date ? a : b)).model_version
    : null;
  const decidedCurrentVersion = currentVersion
    ? decided.filter((p) => p.model_version === currentVersion).length : 0;

  return {
    totalPicks: picks.length,
    decided: decided.length,
    hitRate: decided.length ? wins / decided.length : 0,
    byConfidence: sliceBy(picks, (p) => (p.confidence != null ? [`${Math.floor(p.confidence / 10) * 10}s`] : [])),
    byEdgeType: sliceBy(picks, (p) => (p.edge_type ? [p.edge_type] : [])),
    byFactor: sliceBy(picks, (p) => p.key_factors),
    byPropType: sliceBy(picks, (p) => [p.prop_type]),
    skillModel: modelable.length ? {
      compared: modelable.length,
      agreeRate: agrees.length / modelable.length,
      disagreements: disagrees.length,
      skillRightOnDisagree: disagrees.filter((p) => p.result === "Win").length,
    } : null,
    baselineCorrectRate: baselined.length ? baselineRight.length / baselined.length : null,
    blindMae, blindMaeCount: blind.length,
    completeness: v31.length
      ? { pct: 1 - missingTotal / (v31.length * 3), total: v31.length, missing } : null,
    currentVersion, decidedCurrentVersion,
    reviewDue: decidedCurrentVersion >= REVIEW_SAMPLE,
    smallSample: decided.length < REVIEW_SAMPLE,
  };
}
```

- [ ] **Step 4: Run to verify pass**

Run: `cd dashboard` then `npx vitest run __tests__/eval.test.ts`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/eval.ts dashboard/__tests__/eval.test.ts
git commit -m "feat(eval): summarizeEval — calibration, reason slices, skill-vs-model, completeness, review banner"
```

---

### Task 8: `/api/eval` + Eval tab + ritual runbook; open PR-3

**Files:**
- Create: `dashboard/app/api/eval/route.ts`
- Create: `dashboard/components/EvalPanel.tsx`
- Modify: `dashboard/components/ViewToggle.tsx` (add `"eval"`)
- Modify: `dashboard/components/DashboardShell.tsx` (render it)
- Modify: `docs/the-edge-runbook.md` (the ritual)

- [ ] **Step 1: Create `dashboard/app/api/eval/route.ts`**

```ts
import { NextResponse } from "next/server";
import { listAllPicks } from "@/lib/airtableServer";
import { summarizeEval } from "@/lib/eval";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const picks = await listAllPicks();
    return NextResponse.json({ summary: summarizeEval(picks) });
  } catch (e) {
    // Degrade like /api/picks: the tab renders a message instead of breaking.
    return NextResponse.json({ summary: null, error: String(e) }, { status: 200 });
  }
}
```

- [ ] **Step 2: Create `dashboard/components/EvalPanel.tsx`**

```tsx
"use client";
import { useEffect, useState } from "react";
import type { EvalSummary, EvalGroup } from "@/lib/eval";
import { REVIEW_SAMPLE } from "@/lib/eval";
import { fmtPct } from "@/lib/format";

const fmtClv = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}`);

function GroupRows({ title, groups }: { title: string; groups: Record<string, EvalGroup> }) {
  const entries = Object.entries(groups).filter(([, g]) => g.decided > 0)
    .sort((a, b) => b[1].decided - a[1].decided);
  if (entries.length === 0) return null;
  return (
    <div className="mb-3">
      <div className="mb-1 text-xs uppercase tracking-wide text-neutral-500">{title}</div>
      {entries.map(([k, g]) => (
        <div key={k} className="flex items-center justify-between border-b border-neutral-900 py-1">
          <span>{k}</span>
          <span className="text-neutral-400">
            {fmtPct(g.hitRate)} ({g.wins}/{g.decided})
            <span className="ml-3 text-neutral-500">CLV {fmtClv(g.avgClv)}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

export function EvalPanel() {
  const [summary, setSummary] = useState<EvalSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/eval", { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setSummary(j.summary ?? null); setError(j.error ?? null); })
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="mt-4 rounded border border-red-900/50 bg-red-950/30 p-3 text-xs text-red-400">Eval failed to load: {error}</div>;
  if (!summary) return <div className="mt-4 text-sm text-neutral-600">Loading…</div>;

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      {summary.reviewDue && (
        <div className="mb-3 rounded border border-amber-900/50 bg-amber-950/30 p-2 text-xs text-amber-300">
          Review due — {summary.decidedCurrentVersion} decided picks on {summary.currentVersion}. Bring this tab to a
          session, read the worst cohorts&apos; Reasoning cards, revise the skill, bump Model Version.
        </div>
      )}
      {summary.smallSample && (
        <div className="mb-3 text-xs text-neutral-600">
          Small sample ({summary.decided} decided &lt; {REVIEW_SAMPLE}) — patterns below are noise until proven otherwise.
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Decided" value={`${summary.decided} / ${summary.totalPicks}`} />
        <Tile label="Hit rate" value={summary.decided ? fmtPct(summary.hitRate) : "—"} />
        <Tile label="Blind proj. MAE" value={summary.blindMae != null ? `${summary.blindMae.toFixed(2)} (${summary.blindMaeCount})` : "—"} />
        <Tile label="Logging complete" value={summary.completeness ? fmtPct(summary.completeness.pct) : "—"}
          warn={summary.completeness != null && summary.completeness.pct < 1} />
      </div>

      {summary.completeness && summary.completeness.pct < 1 && (
        <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-300">
          Missing on v3.1+ picks: {Object.entries(summary.completeness.missing)
            .filter(([, n]) => n > 0).map(([k, n]) => `${k}: ${n}`).join(" · ")} — the skill skipped required fields.
        </div>
      )}

      {summary.skillModel && (
        <div className="mb-3 rounded border border-neutral-800 bg-neutral-900/50 p-2 text-xs">
          <span className="text-neutral-500">Skill vs model: </span>
          agree {fmtPct(summary.skillModel.agreeRate)} of {summary.skillModel.compared};
          on {summary.skillModel.disagreements} disagreements the skill won {summary.skillModel.skillRightOnDisagree}
          {summary.baselineCorrectRate != null && <> · baseline lean correct {fmtPct(summary.baselineCorrectRate)}</>}
        </div>
      )}

      <GroupRows title="By confidence" groups={summary.byConfidence} />
      <GroupRows title="By edge type" groups={summary.byEdgeType} />
      <GroupRows title="By key factor" groups={summary.byFactor} />
      <GroupRows title="By prop type" groups={summary.byPropType} />
      {summary.decided === 0 && <div className="text-neutral-600">No decided picks yet — this tab fills in as grading runs.</div>}
    </div>
  );
}

function Tile({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`text-lg font-medium ${warn ? "text-red-400" : "text-neutral-200"}`}>{value}</div>
    </div>
  );
}
```

- [ ] **Step 3: Wire the tab**

`dashboard/components/ViewToggle.tsx`:

```ts
export type View = "focus" | "board" | "ledger" | "builder" | "clv" | "eval";
```

and after `{tab("clv", "CLV")}`:

```tsx
      {tab("eval", "Eval")}
```

`dashboard/components/DashboardShell.tsx` — import `{ EvalPanel }` from `./EvalPanel`, and extend the view ternary (after the `view === "clv"` branch):

```tsx
      ) : view === "eval" ? (
        <EvalPanel />
```

- [ ] **Step 4: The ritual, in the runbook**

Append to `docs/the-edge-runbook.md`:

```markdown
---

## The review ritual (learning loop)

The **Eval** tab shows a "Review due" banner every 25 decided picks under the current
Model Version. When it fires:

1. Open the Eval tab in a session with Claude.
2. Read the worst cohorts first — lowest hit-rate Edge Type / Key Factor slices with
   real sample sizes — and pull those picks' **Reasoning** cards from Airtable. Read
   what the logic actually said; don't guess from the tags.
3. Decide specific skill changes (weighting, a heuristic to kill, a factor to demand
   an ingestor for). Ship them; rebuild + re-upload the skill bundle.
4. **Bump Model Version** (v3.1 → v3.2) in the skill. This resets the banner and keeps
   cohorts comparable — the next 25 picks measure whether the change actually helped.

Never rename a Key Factors tag (it orphans history). Add tags only alongside the data
ingestor that feeds them.
```

- [ ] **Step 5: Full check, commit, PR-3**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build`
Expected: all pass, build clean.

```bash
git add dashboard/app/api/eval/route.ts dashboard/components/EvalPanel.tsx dashboard/components/ViewToggle.tsx dashboard/components/DashboardShell.tsx docs/the-edge-runbook.md
git commit -m "feat(eval): /api/eval + Eval tab (calibration, reason slices, completeness, review banner) + ritual runbook"
git push -u origin feat/eval-tab
gh pr create --title "feat: Eval tab — the learning loop's read surface" --body "summarizeEval over all picks: reliability by confidence, hit-rate/CLV by edge type + key factor + prop type, skill-vs-model, blind-projection MAE, logging completeness, review-due banner at 25 decided picks per Model Version. Ritual documented in the runbook."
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

- [ ] **Step 2: Confirm the three nightly workflows are green**

`gh run list --limit 6` — latest `clv`, `grade`, and `scan` runs all `completed success`. In Airtable, the Picks table shows all nine learning-loop/CLV fields.

- [ ] **Step 3: MANUAL — deploy (needs explicit per-session OK)**

```bash
cd dashboard
npx vercel --prod --yes
```

- [ ] **Step 4: Post-deploy smoke**

- **Eval** tab renders behind Basic Auth; with no decided picks it shows the small-sample note and "No decided picks yet" — correct for now.
- `/api/eval` unauthenticated → 401.
- Remind the user of the standing manual step: **upload `the-edge.skill` v3.1** (Task 5 Step 5) if not yet done — until then new picks won't carry the provenance fields and the completeness tile will show it.
- After the first graded night: Eval tiles populate; spot-check one pick's Result against the box score and its Key Factors against its Reasoning card.

---

## Out of scope (per spec)

Retro-analysis tooling over Reasoning blobs (~100+ picks), automatic tuning, `Model Mu` backfill, sharper scan inputs (sub-project 2 — build ingestors for the six tags that lack data: `platoon`, `lineup-spot`, `rest-workload`, `bullpen`, `umpire`, `injury-news`), dashboard redesign (sub-project 3).
