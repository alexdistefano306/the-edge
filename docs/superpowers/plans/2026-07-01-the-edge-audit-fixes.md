# The Edge — Audit Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix all findings from the 2026-07-01 audit of The Edge website + prediction workflow: Builder probability/side/line bugs, UTC slip-date bug, open public API, blind-export line leak, uncalibrated-probability guards (reliability curve + shrinkage), direction-aware correlation, exact Flex EV, winner's-curse focus ranking, Airtable pagination, 1.6 MB page payload, and repo/doc housekeeping.

**Architecture:** Two codebases in one repo — Python `edge/` (scan/rank/settle, tested with pytest) and Next.js 14 `dashboard/` (App Router, tested with Vitest). All fixes are surgical edits to existing pure functions plus small UI wiring; no new subsystems. Work ships as 7 small PRs (branch → PR → merge), then one manual Vercel deploy + one manual skill-bundle upload at the end.

**Tech Stack:** Python 3.12 + pytest · TypeScript 5.5 / Next.js 14 / React 18 · Vitest 2 · Airtable REST API · Vercel (manual deploy) · GitHub Actions.

## Global Constraints

- **Never commit secrets** — auth credentials go in Vercel env vars / GitHub secrets only.
- **Merge ≠ live:** the Vercel `dashboard` project does NOT auto-deploy. Prod deploy is `cd dashboard && npx vercel --prod --yes` and requires the user's explicit per-session OK (Task 19 verification).
- The live `/the-edge` skill is an **uploaded Claude Desktop artifact** — editing `the-edge-SKILL-v3.0.md` changes nothing at runtime until `the-edge.skill` is rebuilt and the **user uploads it** (Task 9).
- Run commands from repo root `C:\Users\Alex\Documents\Claude\Projects\The Edge Prediction Model` unless a step says otherwise. Shell is Windows; use `cd dashboard` then the command, not `&&` chains in PowerShell.
- Test commands: Python = `python -m pytest tests/ -q`; dashboard = `cd dashboard` then `npx vitest run` (all) or `npx vitest run __tests__/<file>.test.ts` (one file); types = `cd dashboard` then `npx tsc --noEmit`.
- Keep files under 500 lines. Follow existing code style (compact, comment only non-obvious constraints).
- Commit messages: conventional commits (`fix:`, `feat:`, `chore:`, `docs:`). No `Co-Authored-By` trailer (project rule).
- PR grouping (branch names in parentheses): PR-1 Tasks 1–5 (`fix/builder-correctness`), PR-2 Task 6 (`feat/site-auth`), PR-3 Tasks 7–9 (`fix/blind-export-leak`), PR-4 Tasks 10–11 (`feat/calibration-ranking`), PR-5 Tasks 12–14 (`feat/slip-math`), PR-6 Tasks 15–17 (`perf/board-and-pagination`), PR-7 Task 18 (`chore/housekeeping`). Create the branch at the start of each PR's first task; open the PR with `gh pr create` after its last task; merge with a merge commit.

---

### Task 1: Side-consistent probability fallback in `buildLegs`

The bug: `dashboard/lib/slipBuilder.ts:34` falls back to `p.projection?.prob_over ?? e.my_p`. Every focus prop has a projection, so `my_p` is dead code — and `prob_over` is the probability of the **over** while the leg's side can be **under**. An under leg with P(over)=0.38 gets prob 0.38 instead of 0.62, corrupting `allHitProb`, EV, and Kelly.

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts:34`
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Consumes: `Edge.my_p` (already the probability of the leaned side, `dashboard/lib/types.ts:33-38`).
- Produces: `buildLegs` unchanged signature; `BuilderLeg.prob` is now always the probability of `BuilderLeg.side`.

- [ ] **Step 1: Create the PR-1 branch**

```bash
git checkout main
git pull
git checkout -b fix/builder-correctness
```

- [ ] **Step 2: Write the failing test**

Add to the `describe("buildLegs", ...)` block in `dashboard/__tests__/slipBuilder.test.ts`. The existing `prop()` helper hardcodes an over-side edge, so build the under-side prop explicitly:

```ts
  it("uses the side-consistent probability for under-lean legs with no logged pick", () => {
    const p = prop({ player: "U", prop_type: "Strikeouts", line: 6.5 });
    p.projection = { mu: 5.1, prob_over: 0.38, variance_class: "med", lean: "UNDER" };
    p.edge = { my_p: 0.62, side: "under",
      best: { platform: "Underdog", breakeven: 0.55, edge: 0.07, source: "underdog_real", american: -130, multiplier: 1.0 },
      by_platform: { Underdog: { breakeven: 0.55, edge: 0.07, source: "underdog_real", american: -130, multiplier: 1.0 } } };
    const legs = buildLegs([p], []);
    expect(legs[0].side).toBe("under");
    expect(legs[0].prob).toBeCloseTo(0.62, 4);   // NOT 0.38 (prob_over)
  });
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: the new test FAILS with `expected 0.38 to be close to 0.62`.

- [ ] **Step 4: Fix the fallback**

In `dashboard/lib/slipBuilder.ts`, change line 34 from:

```ts
    const prob = confidence != null ? confidence / 100 : (p.projection?.prob_over ?? e.my_p);
```

to:

```ts
    // e.my_p is already the probability of e.side; prob_over is the OVER prob and is
    // wrong for under-lean legs.
    const prob = confidence != null ? confidence / 100 : e.my_p;
```

- [ ] **Step 5: Run the file's tests to verify all pass**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: ALL PASS (the old "board prob_over fallback" test at line 38 still passes because that fixture's `my_p` equals its `prob_over`; update its comment from `// board prob_over fallback` to `// board my_p fallback`).

- [ ] **Step 6: Commit**

```bash
git add dashboard/lib/slipBuilder.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "fix(builder): use side-consistent my_p fallback, not prob_over"
```

---

### Task 2: Logged pick drives the leg's side and line; flag board disagreement

Two bugs: (a) `buildLegs` ignores `pick.direction` — if the skill called UNDER on a board OVER-lean, the leg shows the board's side wearing the skill's confidence for the opposite direction; (b) the leg saves the **board** line, but the skill's Line Reveal logs the DFS-app line actually bet, and `settle_run.py` grades whatever line the slip stored — so slips can settle against a line nobody bet.

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts` (`BuilderLeg` interface + `buildLegs`)
- Modify: `dashboard/components/Builder.tsx` (mismatch badge)
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Consumes: `SkillPick.direction: "over" | "under"`, `SkillPick.line: number` (`dashboard/lib/airtableServer.ts:101-105`). Note `fieldsToPick` defaults a missing Line to `0` — treat `line <= 0` as "not logged".
- Produces: `BuilderLeg` gains `sideMismatch: boolean`. When `hasLoggedPick`: `side = pick.direction`, `line = pick.line (if > 0)`. Downstream (Task 5's `offeredOn`, Builder save) uses these.

- [ ] **Step 1: Write the failing tests**

In `dashboard/__tests__/slipBuilder.test.ts`, first extend the `pick` helper (line 21) to accept a direction and keep all existing call sites working:

```ts
const pick = (player: string, prop_type: string, line: number, confidence: number, team = "DET", opponent = "CLE",
              direction: "over" | "under" = "over"): SkillPick =>
  ({ player, prop_type, line, direction, confidence, team, opponent, game_date: "2026-06-26", result: "Pending", bet_status: "BET" });
```

Then add to `describe("buildLegs", ...)`:

```ts
  it("a logged pick's direction and line override the board lean", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];   // board lean: over
    const legs = buildLegs(props, [pick("A", "Hits", 2.5, 70, "DET", "CLE", "under")]);
    expect(legs[0].side).toBe("under");        // skill's call wins
    expect(legs[0].line).toBe(2.5);            // the line the skill revealed (what you bet)
    expect(legs[0].prob).toBeCloseTo(0.70, 4); // confidence applies to the pick's side
    expect(legs[0].sideMismatch).toBe(true);   // board leaned over — flag it
  });
  it("no mismatch flag when pick and board agree; unlogged legs never mismatch", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 64)]);
    expect(legs.find((l) => l.player === "A")!.sideMismatch).toBe(false);
    expect(legs.find((l) => l.player === "B")!.sideMismatch).toBe(false);
  });
  it("a pick with no logged line (0) keeps the board line", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 0, 64)]);
    expect(legs[0].line).toBe(1.5);
  });
```

Also extend the existing test at line 46 (`"matches a pick ... line is NOT a join key"`) with one assertion: `expect(legs[0].line).toBe(1.0);` — the revealed line is now what the leg carries.

- [ ] **Step 2: Run tests to verify the new ones fail**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: 3 new tests + the extended assertion FAIL (`sideMismatch` undefined, line 1.5 ≠ 2.5).

- [ ] **Step 3: Implement in `slipBuilder.ts`**

Add to the `BuilderLeg` interface (after `bet_status`):

```ts
  sideMismatch: boolean;          // logged pick's direction contradicts the board lean
```

Replace the body of the `for` loop in `buildLegs` with:

```ts
    const e = p.edge;
    if (!e || !e.best) continue;
    const pk = byKey.get(pickKey(p.player, p.prop_type));
    const confidence = pk?.confidence ?? null;
    // The skill's reasoning is the selector: a logged pick's direction and revealed line
    // override the board lean/line (the revealed line is the one actually bet and settled).
    const side = pk ? pk.direction : e.side;
    const line = pk && pk.line > 0 ? pk.line : p.line;
    const sideMismatch = pk != null && pk.direction !== e.side;
    // e.my_p is already the probability of e.side; prob_over is the OVER prob and is
    // wrong for under-lean legs.
    const prob = confidence != null ? confidence / 100 : e.my_p;
    legs.push({
      player: p.player, team: p.team, opponent: p.opponent,
      prop_type: p.prop_type, line, side,
      confidence, bet_status: pk?.bet_status ?? null, prob, hasLoggedPick: pk != null, sideMismatch,
      byPlatform: e.by_platform, bestPlatform: e.best.platform, american: e.best.american,
    });
```

Also update the routing test helper `legOn` in the test file (line 101) to include `sideMismatch: false,` so it still type-checks.

- [ ] **Step 4: Run tests + types**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts` and `npx tsc --noEmit`
Expected: ALL PASS, tsc clean.

- [ ] **Step 5: Surface the mismatch in the Builder UI**

In `dashboard/components/Builder.tsx`, inside the selected-slip row `<span>` (after the `corr` badge, around line 91) and inside the pickable-list button label (after `<BetTag status={l.bet_status} />`, line 103), add:

```tsx
              {l.sideMismatch && <span className="ml-2 text-amber-400" title="skill called the opposite side of the board lean — platform odds shown are for the board's side; verify at the book">side≠board</span>}
```

- [ ] **Step 6: Full dashboard check + commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: all tests pass, tsc clean.

```bash
git add dashboard/lib/slipBuilder.ts dashboard/components/Builder.tsx dashboard/__tests__/slipBuilder.test.ts
git commit -m "fix(builder): logged pick's direction + revealed line drive the leg; flag side mismatch"
```

---

### Task 3: Slip date in ET, not UTC

`buildSlipFromInput` defaults the slip date to `new Date().toISOString().slice(0, 10)` — UTC. After ~8 pm ET a slip gets tomorrow's date; `settle_run.py` looks up box scores by that date, so the slip settles against the wrong game (or never). The repo already has the fix pattern: `etDateString()` in `dashboard/lib/dates.ts`.

**Files:**
- Modify: `dashboard/lib/betValidate.ts:37`
- Test: `dashboard/__tests__/betValidate.test.ts`

**Interfaces:**
- Consumes: `etDateString(d?: Date): string` from `dashboard/lib/dates.ts`.
- Produces: `Slip.date` defaults to today's **ET** calendar date.

- [ ] **Step 1: Write the failing test**

Add to `dashboard/__tests__/betValidate.test.ts` (import `etDateString` from `@/lib/dates` at the top; reuse whatever minimal valid input the existing tests build — a one-leg Underdog Power slip like `{ platform: "Underdog", play_type: "Power", stake: 10, legs: [{ player: "A", prop_type: "Hits", line: 1.5, side: "over", american: null, multiplier: 1, edge: null }] }`):

```ts
  it("defaults the slip date to the ET calendar date (evening UTC rollover guard)", () => {
    const slip = buildSlipFromInput({ platform: "Underdog", play_type: "Power", stake: 10,
      legs: [{ player: "A", prop_type: "Hits", line: 1.5, side: "over", american: null, multiplier: 1, edge: null }] });
    expect(slip.date).toBe(etDateString());
  });
```

- [ ] **Step 2: Run to verify it fails (or passes only by coincidence of clock)**

Run: `cd dashboard` then `npx vitest run __tests__/betValidate.test.ts`
Expected: FAILS whenever the machine's UTC date ≠ ET date (evenings). If it happens to pass right now, proceed — the implementation change is still the point; note it in the commit body.

- [ ] **Step 3: Implement**

In `dashboard/lib/betValidate.ts`, add the import and change line 37:

```ts
import { etDateString } from "./dates";
```

```ts
    date: String(input.date ?? etDateString()),
```

- [ ] **Step 4: Run tests, commit**

Run: `cd dashboard` then `npx vitest run __tests__/betValidate.test.ts`
Expected: PASS.

```bash
git add dashboard/lib/betValidate.ts dashboard/__tests__/betValidate.test.ts
git commit -m "fix(bets): default slip date to ET, not UTC (settle grades by this date)"
```

---

### Task 4: Confidence shrinkage until calibration graduates

Kelly consumes `confidence/100` (and `my_p`) as true probabilities, but nothing has validated them yet — Kelly systematically overbets on overconfident inputs. Shrink every leg probability toward 0.5 by a fixed factor until the 50-decided-pick graduation bar (`edge/calibrate.py: GRADUATION_SAMPLE`) is met and says otherwise.

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts` (new `shrinkProb`, applied in `buildLegs`)
- Modify: `dashboard/components/Builder.tsx` (label the shrink)
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Produces: `export const CONFIDENCE_SHRINK = 0.6` and `export function shrinkProb(p: number, shrink?: number): number`. `BuilderLeg.prob` is now the **shrunk** probability of the leg's side; `BuilderLeg.confidence` stays the raw logged value for display.

- [ ] **Step 1: Write the failing tests**

Add a new describe block to `dashboard/__tests__/slipBuilder.test.ts` (add `shrinkProb` to the import list):

```ts
describe("shrinkProb", () => {
  it("shrinks toward a coin flip by the shrink factor", () => {
    expect(shrinkProb(0.70)).toBeCloseTo(0.62, 6);   // 0.5 + 0.2*0.6
    expect(shrinkProb(0.30)).toBeCloseTo(0.38, 6);
    expect(shrinkProb(0.5)).toBeCloseTo(0.5, 6);
  });
  it("buildLegs applies it to both logged confidence and the board fallback", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 70)]);
    expect(legs.find((l) => l.player === "A")!.prob).toBeCloseTo(0.62, 4);  // shrunk 0.70
    expect(legs.find((l) => l.player === "A")!.confidence).toBe(70);        // raw for display
    expect(legs.find((l) => l.player === "B")!.prob).toBeCloseTo(0.56, 4);  // shrunk my_p 0.6
  });
});
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: new tests FAIL (`shrinkProb is not a function`).

- [ ] **Step 3: Implement**

In `dashboard/lib/slipBuilder.ts`, above `buildLegs`:

```ts
/** Shrink a probability toward a coin flip. Skill confidence and the model's my_p are
 * uncalibrated until the graduation bar (50 decided picks, edge/calibrate.py) — feeding
 * them raw into Kelly/EV systematically overbets. Retire or retune once the reliability
 * curve (calibrate.py by_confidence) validates them. */
export const CONFIDENCE_SHRINK = 0.6;
export function shrinkProb(p: number, shrink = CONFIDENCE_SHRINK): number {
  return 0.5 + (p - 0.5) * shrink;
}
```

In `buildLegs`, change the prob line (from Task 2) to:

```ts
    const prob = shrinkProb(confidence != null ? confidence / 100 : e.my_p);
```

- [ ] **Step 4: Update the existing expectations that used raw probs**

In `dashboard/__tests__/slipBuilder.test.ts`:
- Line ~32 (`a.prob`): `expect(a.prob).toBeCloseTo(0.584, 4);` // shrunk 0.64
- Line ~38 (`b.prob`): `expect(b.prob).toBeCloseTo(0.56, 4);   // shrunk board my_p fallback`
- Task 1's under-side test: `expect(legs[0].prob).toBeCloseTo(0.572, 4);` // shrunk 0.62
- Task 2's direction test: `expect(legs[0].prob).toBeCloseTo(0.62, 4);` // shrunk 0.70
- `allHitProb` "independent legs multiply" (conf 60 & 50 → 0.56 & 0.5): `expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5, 4);`
- `allHitProb` "one haircut per extra same-game leg": `expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5 * 0.9, 4);` (Task 13 changes this again — that's fine, tasks are sequential.)

- [ ] **Step 5: Label it in the UI**

In `dashboard/components/Builder.tsx`, change the win-prob stat (line ~112):

```tsx
          <Stat label="Win prob (shrunk)" value={fmtPct(selected.length ? winP : null)} />
```

- [ ] **Step 6: Run all dashboard tests + types, commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS.

```bash
git add dashboard/lib/slipBuilder.ts dashboard/components/Builder.tsx dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): shrink uncalibrated probabilities toward 0.5 before Kelly/EV"
```

---

### Task 5: Platform-availability guard in the Builder

Building a PrizePicks slip from a leg only priced on Underdog silently uses `multiplier ?? 1` and records the bet anyway. Add a pure `offeredOn` helper, grey out unavailable legs, and block Send-to-Ledger while any selected leg isn't offered on the chosen platform. Then open PR-1.

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts` (add `offeredOn`)
- Modify: `dashboard/components/Builder.tsx`
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Produces: `export function offeredOn(leg: BuilderLeg, platform: string): boolean`.

- [ ] **Step 1: Write the failing test**

```ts
describe("offeredOn", () => {
  it("true only when the leg has pricing for that platform", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];  // Underdog-only fixture
    const [leg] = buildLegs(props, []);
    expect(offeredOn(leg, "Underdog")).toBe(true);
    expect(offeredOn(leg, "PrizePicks")).toBe(false);
  });
});
```

(Add `offeredOn` to the test file's import.)

- [ ] **Step 2: Run to verify it fails**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: FAIL (`offeredOn is not a function`).

- [ ] **Step 3: Implement in `slipBuilder.ts`** (after `bestBook`)

```ts
/** Whether this leg has pricing on the given platform (byPlatform holds only the
 * platforms that actually offer the prop). */
export function offeredOn(leg: BuilderLeg, platform: string): boolean {
  return leg.byPlatform[platform] != null;
}
```

- [ ] **Step 4: Wire into `Builder.tsx`**

Import `offeredOn` from `@/lib/slipBuilder`. Add below the `route` memo (line ~47):

```ts
  const notOnPlatform = useMemo(() => selected.filter((l) => !offeredOn(l, platform)), [selected, platform]);
```

In the pickable list button (line ~102), disable unavailable legs:

```tsx
          {pickable.map((l) => {
            const ok = offeredOn(l, platform);
            return (
              <button key={l.player + l.prop_type + l.line} onClick={() => ok && add(l)} disabled={!ok}
                className={`flex w-full items-center justify-between border-b border-neutral-900 py-1 text-left ${ok ? "hover:bg-neutral-900" : "opacity-40 cursor-not-allowed"}`}>
                <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}<BetTag status={l.bet_status} />
                  {l.sideMismatch && <span className="ml-2 text-amber-400" title="skill called the opposite side of the board lean — platform odds shown are for the board's side; verify at the book">side≠board</span>}
                  {!ok && <span className="ml-2 text-[10px] uppercase text-neutral-600">not on {platform}</span>}
                </span>
                <span className="text-neutral-500">{l.confidence != null ? `${l.confidence}%` : "—"} · {l.bestPlatform}</span>
              </button>
            );
          })}
```

Add a warning above the save button and gate it (replace the existing button block, line ~134):

```tsx
        {notOnPlatform.length > 0 && <div className="mt-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">
          Not offered on {platform}: {notOnPlatform.map((l) => l.player).join(", ")} — switch platform or remove.
        </div>}
        <button disabled={saving || selected.length === 0 || notOnPlatform.length > 0} onClick={save} className="mt-4 w-full rounded bg-emerald-700 px-3 py-2 font-medium text-white disabled:opacity-40">
          {saving ? "Saving…" : "Send to Ledger"}
        </button>
```

- [ ] **Step 5: Run everything, commit, open PR-1**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS.

```bash
git add dashboard/lib/slipBuilder.ts dashboard/components/Builder.tsx dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): block slips containing legs not offered on the chosen platform"
git push -u origin fix/builder-correctness
gh pr create --title "fix(builder): correctness — side/line/prob/date bugs + platform guard + shrinkage" --body "Fixes audit findings 1-3: side-consistent probs, pick direction+line drive legs, ET slip dates, platform availability guard, confidence shrinkage until calibration graduates."
```

After user/self review: `gh pr merge --merge`.

---

### Task 6: HTTP Basic Auth for the whole site (PR-2)

`GET /api/bets`, `GET /api/picks` are publicly readable and `POST /api/bets` is an open write to Airtable on `dashboard-beige-phi-85.vercel.app`. Protect everything with Basic Auth via Next.js middleware. Nothing else calls the dashboard's API (scan publishes to Blob; the skill and settle write to Airtable directly), so only the user's browser is affected — it prompts once and remembers.

**Files:**
- Create: `dashboard/lib/auth.ts`
- Create: `dashboard/middleware.ts`
- Test: `dashboard/__tests__/auth.test.ts`

**Interfaces:**
- Produces: `checkBasicAuth(header: string | null, user: string, pass: string): boolean` (pure, edge-runtime safe — uses `atob`, no Node Buffer).
- Env (Vercel, production): `DASH_USER`, `DASH_PASS`. **Fail-open when unset** so local dev and Vitest need no setup — the deploy verification step below confirms prod actually 401s.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/site-auth
```

Create `dashboard/__tests__/auth.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { checkBasicAuth } from "@/lib/auth";

const basic = (u: string, p: string) => "Basic " + Buffer.from(`${u}:${p}`).toString("base64");

describe("checkBasicAuth", () => {
  it("accepts the exact user:pass", () => {
    expect(checkBasicAuth(basic("alex", "hunter2"), "alex", "hunter2")).toBe(true);
  });
  it("rejects wrong password, wrong scheme, junk, and missing header", () => {
    expect(checkBasicAuth(basic("alex", "wrong"), "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth("Bearer abc", "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth("Basic not-base64!!!", "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth(null, "alex", "hunter2")).toBe(false);
  });
  it("handles a password containing a colon", () => {
    expect(checkBasicAuth(basic("alex", "a:b:c"), "alex", "a:b:c")).toBe(true);
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/auth.test.ts`
Expected: FAIL (module `@/lib/auth` not found).

- [ ] **Step 3: Implement `dashboard/lib/auth.ts`**

```ts
/** Pure Basic-Auth check, edge-runtime safe (atob, no Buffer). The password may
 * contain colons — split on the first only. */
export function checkBasicAuth(header: string | null, user: string, pass: string): boolean {
  if (!header || !header.startsWith("Basic ")) return false;
  let decoded: string;
  try { decoded = atob(header.slice(6)); } catch { return false; }
  const i = decoded.indexOf(":");
  if (i < 0) return false;
  return decoded.slice(0, i) === user && decoded.slice(i + 1) === pass;
}
```

- [ ] **Step 4: Run to verify pass**

Run: `cd dashboard` then `npx vitest run __tests__/auth.test.ts`
Expected: PASS.

- [ ] **Step 5: Create `dashboard/middleware.ts`**

```ts
import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { checkBasicAuth } from "@/lib/auth";

/** Site-wide Basic Auth. The ledger/picks APIs write to and read from Airtable, so the
 * public Vercel URL must not be open. Fails OPEN when DASH_USER/DASH_PASS are unset so
 * local dev needs no setup — the deploy checklist verifies prod returns 401. */
export function middleware(req: NextRequest) {
  const user = process.env.DASH_USER, pass = process.env.DASH_PASS;
  if (!user || !pass) return NextResponse.next();
  if (checkBasicAuth(req.headers.get("authorization"), user, pass)) return NextResponse.next();
  return new NextResponse("auth required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="The Edge"' },
  });
}

export const config = { matcher: ["/((?!_next/static|_next/image|icon.svg).*)"] };
```

- [ ] **Step 6: Full check, commit, PR**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, and `npx next build` (middleware compiles under the edge runtime — the build catches runtime-API mistakes tests can't).
Expected: all pass, build succeeds.

```bash
git add dashboard/lib/auth.ts dashboard/middleware.ts dashboard/__tests__/auth.test.ts
git commit -m "feat(auth): site-wide Basic Auth middleware (open Airtable write was public)"
git push -u origin feat/site-auth
gh pr create --title "feat(auth): Basic Auth for the dashboard + APIs" --body "Closes the open POST /api/bets write and public ledger/picks reads. Env: DASH_USER/DASH_PASS (prod); fails open locally."
```

- [ ] **Step 7: MANUAL (user or explicit-OK session) — set env + verify after deploy**

```bash
cd dashboard
npx vercel env add DASH_USER production     # enter a username at the prompt
npx vercel env add DASH_PASS production     # enter a strong password at the prompt
```

After the final deploy (Task 19): `curl -s -o NUL -w "%{http_code}" https://dashboard-beige-phi-85.vercel.app/api/bets` must print **401**, and the browser must prompt. If it prints 200, the env vars didn't take — stop and fix before any real data flows.

---

### Task 7: De-leak the blind export (dashboard side) — PR-3

`buildExport` withholds `line` but ships `projection.prob_over`/`lean` (line-relative), `recent_form.games[].over` (each game vs the current line — brackets the line exactly), `over_count`, and `over_rate_vs_current_line`. The "blind" skill can trivially reconstruct the line. Strip all line-derived fields when lines are withheld; keep the full payload when the user opts into "include lines".

**Files:**
- Modify: `dashboard/lib/exportList.ts`
- Test: `dashboard/__tests__/exportList.test.ts`

**Interfaces:**
- Consumes: `Projection`, `RecentForm` from `dashboard/lib/types.ts`.
- Produces: blind export item shape — `projection: { mu, variance_class }`, `recent_form: { stat_key, games: [{date, opp, value}], sample, l5_avg, l15_avg }`. The v3.0 skill's packet doc is updated to match in Task 9.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b fix/blind-export-leak
```

Add to `dashboard/__tests__/exportList.test.ts`. If the file already has a projectable-prop helper, reuse it; otherwise add this local one (same shape as slipBuilder.test.ts's — and add `import type { Prop } from "@/lib/types";` at the top if missing):

```ts
function exportProp(): Prop {
  return {
    id: "p-strikeouts-6.5", player: "P", player_id: 1, team: "DET", opponent: "CLE",
    venue: null, prop_type: "Strikeouts", line: 6.5, book: "Underdog",
    projectable: true, in_focus: true, rank: 1, prerank_score: null,
    projection: { mu: 6.2, prob_over: 0.71, variance_class: "stable", lean: "OVER" },
    inputs: { model: "pitcher_k" },
    recent_form: { stat_key: "strikeOuts", sample: 2, over_count: 1, over_rate_vs_current_line: 0.5,
      l5_avg: 6.0, l15_avg: 5.8,
      games: [{ date: "2026-06-28", opp: "CLE", value: 7, over: true },
              { date: "2026-06-22", opp: "KC", value: 5, over: false }] },
    splits: null, opponent_context: null, conditions: null,
    line_history: [], data_gaps: [], skip_reason: null, edge: null,
  } as Prop;
}

  it("blind export strips every line-derived field", () => {
    const [item] = buildExport([exportProp()]);   // includeLines defaults false
    expect(item.line).toBeUndefined();
    expect(item.projection).toEqual({ mu: 6.2, variance_class: "stable" });      // no prob_over/lean
    const rf = item.recent_form as Record<string, unknown>;
    expect(rf.over_count).toBeUndefined();
    expect(rf.over_rate_vs_current_line).toBeUndefined();
    expect((rf.games as Record<string, unknown>[])[0]).toEqual({ date: "2026-06-28", opp: "CLE", value: 7 }); // no over flag
  });
  it("include-lines keeps the full payload (line is revealed anyway)", () => {
    const [item] = buildExport([exportProp()], true);
    expect(item.line).toBe(6.5);
    expect((item.projection as Record<string, unknown>).prob_over).toBe(0.71);
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/exportList.test.ts`
Expected: first new test FAILS (projection still carries prob_over).

- [ ] **Step 3: Implement in `dashboard/lib/exportList.ts`**

```ts
import type { Prop, Projection, RecentForm } from "./types";

/** Blind view of a projection: mu is the Step-1 anchor; prob_over/lean are computed
 * RELATIVE TO THE LINE and would let the skill reconstruct it. */
function blindProjection(p: Projection | null) {
  return p ? { mu: p.mu, variance_class: p.variance_class } : null;
}

/** Blind recent form: raw per-game values only. The over flags / over-rate are vs the
 * current line — with 15 flagged values the line is bracketed exactly. */
function blindRecentForm(rf: RecentForm | null) {
  if (!rf) return null;
  return {
    stat_key: rf.stat_key,
    games: rf.games.map(({ date, opp, value }) => ({ date, opp, value })),
    sample: rf.sample, l5_avg: rf.l5_avg, l15_avg: rf.l15_avg,
  };
}

/** Build the reasoning list for the v3.0 skill. Lines are WITHHELD by default so the
 *  skill reasons blind (Step-0 methodology) — including every line-DERIVED field.
 *  includeLines is an explicit opt-in that ships the full payload. */
export function buildExport(props: Prop[], includeLines = false): Record<string, unknown>[] {
  return props
    .filter((p) => p.projectable)
    .map((p) => {
      const item: Record<string, unknown> = {
        player: p.player,
        team: p.team,
        opponent: p.opponent,
        prop_type: p.prop_type,
        projection: includeLines ? p.projection : blindProjection(p.projection),
        recent_form: includeLines ? p.recent_form : blindRecentForm(p.recent_form),
        splits: p.splits,
        inputs: p.inputs,
        data_gaps: p.data_gaps,
      };
      if (includeLines) item.line = p.line;
      return item;
    });
}
```

- [ ] **Step 4: Run all dashboard tests, commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS.

```bash
git add dashboard/lib/exportList.ts dashboard/__tests__/exportList.test.ts
git commit -m "fix(export): strip line-derived fields from the blind focus export"
```

---

### Task 8: De-leak `focus_set.json` (Python side)

`edge/scan.py:_to_reasoning_packet` builds the same reasoning view for `focus_set.json` with the same leak. Sanitize `reasoning_view` identically; `meta` keeps the line (it exists precisely for the reveal step and is never shown during blind reasoning).

**Files:**
- Modify: `edge/scan.py` (`_to_reasoning_packet`)
- Test: `tests/test_scan.py`

**Interfaces:**
- Produces: `reasoning_view.projection = {mu, variance_class}`; `reasoning_view.recent_form` games carry `{date, opp, value}` only, no `over_count`/`over_rate_vs_current_line`. `meta` unchanged.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_scan.py` (match its existing import style):

```python
from edge.scan import _to_reasoning_packet


def _entry():
    return {
        "player": "P", "team": "DET", "opponent": "CLE", "prop_type": "Strikeouts",
        "line": 6.5, "book": "Underdog", "player_id": 1, "edge": None,
        "projection": {"mu": 6.2, "prob_over": 0.71, "variance_class": "stable", "lean": "OVER"},
        "recent_form": {"stat_key": "strikeOuts", "sample": 2, "over_count": 1,
                        "over_rate_vs_current_line": 0.5, "l5_avg": 6.0, "l15_avg": 5.8,
                        "games": [{"date": "2026-06-28", "opp": "CLE", "value": 7, "over": True},
                                  {"date": "2026-06-22", "opp": "KC", "value": 5, "over": False}]},
        "splits": None, "opponent_context": None, "conditions": None,
        "inputs": {"model": "pitcher_k"}, "data_gaps": [],
    }


def test_reasoning_packet_strips_line_derived_fields():
    rv = _to_reasoning_packet(_entry())["reasoning_view"]
    assert rv["projection"] == {"mu": 6.2, "variance_class": "stable"}          # no prob_over/lean
    assert "over_count" not in rv["recent_form"]
    assert "over_rate_vs_current_line" not in rv["recent_form"]
    assert rv["recent_form"]["games"][0] == {"date": "2026-06-28", "opp": "CLE", "value": 7}


def test_reasoning_packet_meta_keeps_line_for_the_reveal():
    pkt = _to_reasoning_packet(_entry())
    assert pkt["meta"]["line"] == 6.5
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_scan.py -q`
Expected: `test_reasoning_packet_strips_line_derived_fields` FAILS (prob_over present).

- [ ] **Step 3: Implement in `edge/scan.py`**

Replace `_to_reasoning_packet` with:

```python
def _blind_projection(proj):
    """mu is the Step-1 anchor; prob_over/lean are computed vs the line and would let
    the skill reconstruct it."""
    if not proj:
        return None
    return {"mu": proj["mu"], "variance_class": proj["variance_class"]}


def _blind_recent_form(rf):
    """Raw per-game values only — the over flags / over-rate are vs the current line."""
    if not rf:
        return None
    return {
        "stat_key": rf["stat_key"],
        "games": [{"date": g.get("date"), "opp": g.get("opp"), "value": g.get("value")}
                  for g in rf.get("games", [])],
        "sample": rf.get("sample"), "l5_avg": rf.get("l5_avg"), "l15_avg": rf.get("l15_avg"),
    }


def _to_reasoning_packet(entry):
    """A focus entry -> the v3.0 skill's reasoning_view/meta shape. The reasoning view is
    BLIND: the line and every line-derived field are withheld; meta carries the line for
    the reveal step only."""
    return {
        "reasoning_view": {
            "player": entry["player"], "team": entry["team"], "opponent": entry["opponent"],
            "prop_type": entry["prop_type"],
            "projection": _blind_projection(entry["projection"]),
            "recent_form": _blind_recent_form(entry["recent_form"]),
            "splits": entry["splits"],
            "opponent_context": entry["opponent_context"], "conditions": entry["conditions"],
            "inputs": entry["inputs"], "data_gaps": entry["data_gaps"],
        },
        "meta": {"line": entry["line"], "platform": entry["book"],
                 "player_id": entry["player_id"], "edge": entry.get("edge")},
    }
```

- [ ] **Step 4: Run all Python tests, commit**

Run: `python -m pytest tests/ -q`
Expected: ALL PASS (if another test asserted the old packet shape, update it to the blind shape — that's the intended behavior change).

```bash
git add edge/scan.py tests/test_scan.py
git commit -m "fix(scan): blind reasoning packet — strip prob_over/lean/over flags from focus_set"
```

---

### Task 9: Update the skill doc + rebuild the bundle (manual upload)

The v3.0 skill doc shows the old packet (`projection.prob_over` at line ~628) and calls it "a prior to confirm or overturn". Update it to the blind shape, note the change, rebuild `the-edge.skill`, and hand the upload to the user (repo edits don't change the live skill).

**Files:**
- Modify: `the-edge-SKILL-v3.0.md`
- Regenerate: `the-edge.skill`

- [ ] **Step 1: Edit `the-edge-SKILL-v3.0.md`**

Three edits (find by content, not line number — read the file first):
1. In the sample packet (~line 628): replace `"projection": { "mu": 1.8, "prob_over": 0.82, "variance_class": "stable", "lean": "OVER" }` with `"projection": { "mu": 1.8, "variance_class": "stable" }`, and remove `over` flags / `over_count` / `over_rate_vs_current_line` from the sample's `recent_form` if present.
2. Replace the field-note (~line 635) `projection.mu / prob_over / lean — the dashboard model's projected value, over-probability, and directional lean. A **reference anchor ... never the verdict.**` with: `` `projection.mu` / `variance_class` — the dashboard model's projected value and volatility class. A **reference anchor for Step 1's numerical sanity check — never the verdict.** The model's over-probability and lean are line-derived and are deliberately withheld until the Line Reveal.``
3. In the changelog section (~line 792), append: `v3.0.1 — blind export hardened: the focus packet no longer carries prob_over, lean, per-game over flags, over_count, or over_rate_vs_current_line (all line-derived; they let the line be reconstructed during "blind" reasoning). Reasoning inputs are now mu, variance_class, raw game values, splits, opponent context, conditions.` Update the frontmatter `last_updated` line to `July 2026 (v3.0.1 — blind export hardened)`.

- [ ] **Step 2: Rebuild `the-edge.skill`**

The bundle is a ZIP with the single entry `the-edge/SKILL.md`. In PowerShell from repo root:

```powershell
New-Item -ItemType Directory -Force "$env:TEMP\edge-skill\the-edge" | Out-Null
Copy-Item the-edge-SKILL-v3.0.md "$env:TEMP\edge-skill\the-edge\SKILL.md" -Force
Remove-Item the-edge.skill -Force -ErrorAction SilentlyContinue
Compress-Archive -Path "$env:TEMP\edge-skill\the-edge" -DestinationPath the-edge.zip -Force
Rename-Item the-edge.zip the-edge.skill
Remove-Item -Recurse -Force "$env:TEMP\edge-skill"
```

Verify: `python -c "import zipfile; print(zipfile.ZipFile('the-edge.skill').namelist())"` → must include `the-edge/SKILL.md`.

- [ ] **Step 3: Commit + open PR-3**

```bash
git add the-edge-SKILL-v3.0.md the-edge.skill dashboard/lib/exportList.ts
git commit -m "docs(skill): v3.0.1 — blind packet shape (line-derived fields withheld)"
git push -u origin fix/blind-export-leak
gh pr create --title "fix: blind export no longer leaks the line" --body "Strips prob_over/lean/over flags/over_count/over_rate_vs_current_line from the dashboard Export focus and focus_set.json reasoning views; skill doc + bundle updated to v3.0.1."
```

- [ ] **Step 4: MANUAL (user): upload `the-edge.skill` via Claude Desktop's skill UI**, then run `/the-edge` and confirm the banner says **v3.0.1**. The live skill does not change until this is done.

---

### Task 10: Reliability curve in `edge/calibrate.py` (PR-4)

Kelly, EV, and graduation all assume "70% confidence means 70%". Add a by-confidence-bucket breakdown so the first 50 picks produce a readable reliability curve.

**Files:**
- Modify: `edge/calibrate.py` (`calibrate`, `format_report`)
- Test: `tests/test_calibrate.py`

**Interfaces:**
- Produces: `calibrate()` result gains `"by_confidence": {"60s": {"decided": n, "wins": w, "hit_rate": r}, ...}` (decade buckets from the pick's `confidence`; picks with `confidence=None` excluded). `format_report` prints one line per bucket.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/calibration-ranking
```

Add to `tests/test_calibrate.py`:

```python
def test_reliability_buckets_by_confidence_decade():
    rep = calibrate(PICKS)
    # PICKS: Win@68, Loss@66 -> 60s bucket; Win@61 -> 60s too; Push excluded
    assert rep["by_confidence"]["60s"]["decided"] == 3
    assert rep["by_confidence"]["60s"]["wins"] == 2
    assert abs(rep["by_confidence"]["60s"]["hit_rate"] - 2/3) < 1e-9


def test_reliability_excludes_none_confidence():
    rep = calibrate([{"result": "Win", "confidence": None, "edge_type": "X",
                      "prop_type": "Hits", "direction": "OVER",
                      "model_correct": True, "baseline_correct": None}])
    assert rep["by_confidence"] == {}
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_calibrate.py -q`
Expected: FAIL (`KeyError: 'by_confidence'`).

- [ ] **Step 3: Implement**

In `calibrate()` (after the `by_edge`/`by_prop` loop), add:

```python
    by_conf = defaultdict(lambda: {"decided": 0, "wins": 0})
    for p in decided:
        c = p.get("confidence")
        if c is None:
            continue
        b = by_conf[f"{int(c // 10) * 10}s"]
        b["decided"] += 1
        b["wins"] += 1 if p["result"] == "Win" else 0
```

and to the returned dict:

```python
        "by_confidence": {k: {**v, "hit_rate": _rate(v["wins"], v["decided"])}
                          for k, v in sorted(by_conf.items())},
```

In `format_report`, after the by-edge-type lines, add:

```python
    lines.append("Reliability (hit rate by stated confidence):")
    for k, v in rep["by_confidence"].items():
        lines.append(f"  {k}: {v['hit_rate']:.1%} ({v['decided']}) — stated ~{k[:-1]}%")
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_calibrate.py -q`
Expected: ALL PASS.

```bash
git add edge/calibrate.py tests/test_calibrate.py
git commit -m "feat(calibrate): reliability curve — hit rate by confidence decade"
```

---

### Task 11: Fix the winner's-curse focus ranking in `edge/board.py`

`build_board` ranks by best edge, but PrizePicks props share one constant breakeven, so ranking degenerates to "most extreme uncalibrated `prob_over`" — which preferentially selects model errors. Rank with a clamped probability and weight the variance discount into the score (instead of tiebreak-only). Displayed edge stays honest (computed from the true prob).

**Files:**
- Modify: `edge/board.py` (`build_board`)
- Test: `tests/test_board.py`

**Interfaces:**
- Consumes: `VARIANCE_WEIGHT` from `edge/prerank.py` (`{"stable": 1.0, "medium": 0.85, "volatile": 0.7}`), `edge_block`.
- Produces: `build_board` same signature; ranking key = `edge_block(prop, clamp(prob_over))` best edge × variance weight; `RANK_PROB_CLAMP = 0.20` module constant. Entry fields unchanged.

- [ ] **Step 1: Write the failing test**

Add to `tests/test_board.py` (match its existing stub-enrich pattern — read the file first; the shape below adapts to it):

```python
from edge.board import build_board


def _mk_enrich(probs):
    """enrich stub: per-player prob_over + variance_class."""
    def enrich(prop):
        prob, var = probs[prop["player"]]
        return {"projection": {"mu": 1.0, "prob_over": prob, "variance_class": var},
                "inputs": {}, "recent_form": None, "splits": None,
                "opponent_context": None, "conditions": None, "data_gaps": []}
    return enrich


def _pp_prop(player):
    return {"player": player, "prop_type": "Hits", "line": 1.5, "platform": "PrizePicks",
            "platforms": ["PrizePicks"], "team": "DET"}


def test_ranking_clamps_extreme_probs_and_discounts_volatility():
    # A: extreme + volatile (classic model error profile). B: moderate + stable.
    # Unclamped edge ranking would put A first; clamped(0.70) x 0.7 weight ranks B first.
    probs = {"A": (0.95, "volatile"), "B": (0.68, "stable")}
    entries = build_board([_pp_prop("A"), _pp_prop("B")], _mk_enrich(probs), top_n=1)
    by_player = {e["player"]: e for e in entries}
    assert by_player["B"]["rank"] == 1 and by_player["B"]["in_focus"]
    assert by_player["A"]["rank"] == 2 and not by_player["A"]["in_focus"]
    # displayed edge still reflects the TRUE prob, not the clamped one
    assert by_player["A"]["edge"]["my_p"] == 0.95
```

(Arithmetic check: PP breakeven c is the same for both. A: (0.70−c)×0.7; B: (0.68−c)×1.0. With c≈0.5493 (PP_BASE): A≈0.1055, B≈0.1307 → B first.)

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_board.py -q`
Expected: new test FAILS (A ranks first today).

- [ ] **Step 3: Implement**

In `edge/board.py`, import and add the constant near the top:

```python
from edge.prerank import prerank_score, VARIANCE_WEIGHT
```

```python
# Rank with prob_over clamped to 0.5 +/- this. The model's most extreme outputs are
# disproportionately its biggest errors (winner's curse); capping what extremity can buy
# in the ranking keeps them from monopolizing the focus set. Displayed edge stays true.
RANK_PROB_CLAMP = 0.20
```

In `build_board`, replace the scoring block:

```python
        prob_over = e["projection"]["prob_over"]
        eb = edge_block(prop, prob_over)
        prerank = prerank_score(prob_over, e["projection"]["variance_class"])
        clamped = min(max(prob_over, 0.5 - RANK_PROB_CLAMP), 0.5 + RANK_PROB_CLAMP)
        rank_eb = edge_block(prop, clamped)
        rank_edge = rank_eb["best"]["edge"] if rank_eb["best"] else -999.0
        weight = VARIANCE_WEIGHT.get(e["projection"]["variance_class"], 0.85)
        rank_score = rank_edge * weight if rank_edge > -999.0 else -999.0
        scored.append((rank_score, prerank, prop, e, eb))
```

(The clamp never crosses the 0.45/0.55 lean thresholds, so the leaned side — and therefore which platform prices it — is unchanged; `eb`, the stored/displayed edge, is still computed from the true `prob_over`.)

- [ ] **Step 4: Run all Python tests + commit + open PR-4**

Run: `python -m pytest tests/ -q`
Expected: ALL PASS (if an existing ranking test pinned the old order with extreme probs, re-derive its expectation under the new rule — the new rule is the spec).

```bash
git add edge/board.py tests/test_board.py
git commit -m "feat(board): clamp + variance-weight the focus ranking (winner's curse guard)"
git push -u origin feat/calibration-ranking
gh pr create --title "feat: reliability curve + winner's-curse ranking guard" --body "calibrate() gains by_confidence buckets; build_board ranks on clamped, variance-weighted edge while displaying the true edge."
```

---

### Task 12: Direction-aware correlation haircut (PR-5)

`allHitProb` applies one flat haircut per extra same-game leg. Same-**team** stacks are strongly positively correlated (haircut too generous), while cross-team same-game legs are weakly correlated (haircut too harsh), and "my pitcher's Ks over + opposing hitter over" actually pull against each other. Split the haircut by structure and surface anti-correlated pairs as a warning.

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts` (`allHitProb`, new `antiCorrelatedPairs`)
- Modify: `dashboard/components/Builder.tsx` (warning line)
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Produces: `allHitProb(legs, haircut = 0.9)` — same signature; new semantics: within each same-game group, `haircut` applies per extra **same-team** leg and `1 − (1 − haircut)/2` per extra team in the game. `export function antiCorrelatedPairs(legs: BuilderLeg[]): [BuilderLeg, BuilderLeg][]`.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/slip-math
```

Update/add in `dashboard/__tests__/slipBuilder.test.ts` (import `antiCorrelatedPairs`):

```ts
  // REPLACE the old "applies one haircut per extra same-game leg" test with:
  it("cross-team same-game legs get the light haircut", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "B", prop_type: "Runs", line: 0.5, team: "CLE", opponent: "DET" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60, "DET", "CLE"), pick("B", "Runs", 0.5, 50, "CLE", "DET")]);
    // shrunk probs 0.56, 0.5; 2 teams in one game -> one light haircut 1-(1-0.9)/2 = 0.95
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5 * 0.95, 4);
  });
  it("same-team stacks get the full haircut per extra leg", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "B", prop_type: "Total Bases", line: 1.5, team: "DET", opponent: "CLE" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60), pick("B", "Total Bases", 1.5, 50)]);
    // one team, 2 legs -> one full 0.9 haircut, no cross-team factor
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5 * 0.9, 4);
  });

describe("antiCorrelatedPairs", () => {
  it("flags K-over vs opposing-hitter-over in the same game", () => {
    const props = [prop({ player: "P", prop_type: "Strikeouts", line: 6.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "H", prop_type: "Hits", line: 1.5, team: "CLE", opponent: "DET" })];
    const legs = buildLegs(props, []);
    const pairs = antiCorrelatedPairs(legs);
    expect(pairs).toHaveLength(1);
    expect(pairs[0][0].player).toBe("P");
    expect(pairs[0][1].player).toBe("H");
  });
  it("no flag for same-team or different-game combos", () => {
    const props = [prop({ player: "P", prop_type: "Strikeouts", line: 6.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "H", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" })];
    expect(antiCorrelatedPairs(buildLegs(props, []))).toHaveLength(0);
  });
});
```

- [ ] **Step 2: Run to verify failures**

Run: `cd dashboard` then `npx vitest run __tests__/slipBuilder.test.ts`
Expected: the cross-team test FAILS (gets 0.9 not 0.95); `antiCorrelatedPairs` not a function.

- [ ] **Step 3: Implement in `slipBuilder.ts`**

Replace `allHitProb` and add `antiCorrelatedPairs`:

```ts
/** Correlation-adjusted joint hit probability. Structure-aware approximation, not a
 * fitted joint model: within each same-game group, same-TEAM legs share offense/pitcher
 * outcomes (full `haircut` per extra leg) while cross-team legs share only game
 * environment (half-strength haircut per extra team). */
export function allHitProb(legs: BuilderLeg[], haircut = 0.9): number {
  let p = legs.reduce((acc, l) => acc * l.prob, 1);
  const light = 1 - (1 - haircut) / 2;
  for (const group of correlationGroups(legs)) {
    const byTeam = new Map<string, number>();
    for (const l of group) {
      const t = (l.team ?? "?").toUpperCase();
      byTeam.set(t, (byTeam.get(t) ?? 0) + 1);
    }
    for (const n of byTeam.values()) p *= Math.pow(haircut, n - 1); // same-team stack
    p *= Math.pow(light, byTeam.size - 1);                          // cross-team, same game
  }
  return p;
}

/** Pairs that pull AGAINST each other: a pitcher's Strikeouts over needs the opposing
 * lineup to make outs at the plate, which fights that lineup's hitter overs. The haircut
 * model can't express negative correlation, so surface these for the user instead. */
export function antiCorrelatedPairs(legs: BuilderLeg[]): [BuilderLeg, BuilderLeg][] {
  const out: [BuilderLeg, BuilderLeg][] = [];
  for (const a of legs) {
    if (a.prop_type !== "Strikeouts" || a.side !== "over") continue;
    for (const b of legs) {
      if (b.prop_type === "Strikeouts" || b.side !== "over") continue;
      if (a.opponent && b.team && a.opponent.toUpperCase() === b.team.toUpperCase()
          && gameKey(a) === gameKey(b)) out.push([a, b]);
    }
  }
  return out;
}
```

- [ ] **Step 4: Wire the warning into `Builder.tsx`**

Import `antiCorrelatedPairs`. Add a memo next to `corr` (line ~37):

```ts
  const anti = useMemo(() => antiCorrelatedPairs(selected), [selected]);
```

Below the existing same-game warning block (line ~125-127), add:

```tsx
        {anti.length > 0 && <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-300">
          {anti.map(([a, b]) => `${a.player} K-over pulls against ${b.player} ${b.prop_type}-over`).join(" · ")} — these legs fight each other.
        </div>}
```

- [ ] **Step 5: Run all + commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS.

```bash
git add dashboard/lib/slipBuilder.ts dashboard/components/Builder.tsx dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): team-aware correlation haircut + anti-correlated pair warning"
```

---

### Task 13: Exact Flex EV (partial-payout tiers)

`slipEV` treats every slip as binary all-hit-or-bust; Flex miss-tiers add real EV, so Flex slips look worse than they are and Kelly runs on the wrong distribution. Port the partial tables (already in `edge/ledger.py:10-19`) to TS and enumerate outcomes exactly (≤ 2⁸ = 256). Kelly stays Power/single-only.

**Files:**
- Modify: `dashboard/lib/ledger.ts` (partial tables + `flexReturnMultiplier`)
- Modify: `dashboard/lib/slipBuilder.ts` (`flexSlipEV`)
- Modify: `dashboard/components/Builder.tsx` (use it for Flex; hide Kelly for Flex)
- Test: `dashboard/__tests__/ledger.test.ts`, `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Produces in `ledger.ts`: `PRIZEPICKS_FLEX_PARTIAL: Record<number, Record<number, number>>`, `UNDERDOG_FLEX_1/UNDERDOG_FLEX_2: Record<number, number>`, `flexReturnMultiplier(platform: Platform, size: number, hits: number, survivingProduct: number): number | null` (null = that miss count pays nothing).
- Produces in `slipBuilder.ts`: `flexSlipEV(platform: Platform, stake: number, entryMultiplier: number, probs: number[], legMultipliers: number[]): number` — assumes independent legs (document: correlation haircut not applied to tier EV).

- [ ] **Step 1: Write the failing tests**

Add to `dashboard/__tests__/ledger.test.ts` (import the new names):

```ts
describe("flexReturnMultiplier", () => {
  it("PrizePicks pays the flat table and null below it", () => {
    expect(flexReturnMultiplier("PrizePicks", 5, 4, 1)).toBe(2.0);
    expect(flexReturnMultiplier("PrizePicks", 5, 3, 1)).toBe(0.4);
    expect(flexReturnMultiplier("PrizePicks", 5, 2, 1)).toBeNull();
  });
  it("Underdog scales the miss tier by surviving legs' multipliers", () => {
    expect(flexReturnMultiplier("Underdog", 5, 4, 1.2)).toBeCloseTo(2.5 * 1.2, 6);
    expect(flexReturnMultiplier("Underdog", 5, 3, 1)).toBeNull();   // 2 misses at size 5: no tier
  });
});
```

Add to `dashboard/__tests__/slipBuilder.test.ts` (import `flexSlipEV`):

```ts
describe("flexSlipEV", () => {
  it("PP Flex 3 at p=0.6 each: exact tier enumeration", () => {
    // all-hit 0.6^3 pays 3x; exactly-2 (3 x 0.6^2 x 0.4) pays 1.0x; else 0.
    const expReturn = Math.pow(0.6, 3) * 3 + 3 * 0.36 * 0.4 * 1.0;
    expect(flexSlipEV("PrizePicks", 10, 3, [0.6, 0.6, 0.6], [1, 1, 1]))
      .toBeCloseTo(10 * expReturn - 10, 4);
  });
  it("degenerate certainty sanity check", () => {
    expect(flexSlipEV("PrizePicks", 10, 3, [1, 1, 1], [1, 1, 1])).toBeCloseTo(20, 4); // 10*3-10
  });
});
```

- [ ] **Step 2: Run to verify failures**

Run: `cd dashboard` then `npx vitest run __tests__/ledger.test.ts __tests__/slipBuilder.test.ts`
Expected: FAIL (functions not defined).

- [ ] **Step 3: Implement — `dashboard/lib/ledger.ts`** (after the existing tables, mirroring `edge/ledger.py`)

```ts
// Flex partial payouts, mirrored from edge/ledger.py. PP is a flat [size][hits] table;
// Underdog pays the miss-tier base scaled by the SURVIVING legs' multiplier product.
export const PRIZEPICKS_FLEX_PARTIAL: Record<number, Record<number, number>> = {
  3: { 2: 1.0 }, 4: { 3: 1.5 }, 5: { 4: 2.0, 3: 0.4 }, 6: { 5: 2.0, 4: 0.4 },
};
export const UNDERDOG_FLEX_1: Record<number, number> = { 3: 1.09, 4: 1.5, 5: 2.5, 6: 2.6, 7: 2.75, 8: 3 };
export const UNDERDOG_FLEX_2: Record<number, number> = { 6: 0.25, 7: 0.5, 8: 1 };

/** Total-return multiplier for a Flex slip with misses, or null when that miss count
 * pays nothing. `survivingProduct` = product of the HIT legs' payout multipliers (UD). */
export function flexReturnMultiplier(
  platform: Platform, size: number, hits: number, survivingProduct: number,
): number | null {
  const kind = platformKind(platform);
  if (kind === "pp") return PRIZEPICKS_FLEX_PARTIAL[size]?.[hits] ?? null;
  if (kind === "ud") {
    const misses = size - hits;
    const base = misses === 1 ? UNDERDOG_FLEX_1[size] : misses === 2 ? UNDERDOG_FLEX_2[size] : undefined;
    return base === undefined ? null : base * survivingProduct;
  }
  return null;
}
```

- [ ] **Step 4: Implement — `dashboard/lib/slipBuilder.ts`** (after `slipEV`; add `flexReturnMultiplier` and `Platform` to imports)

```ts
import { flexReturnMultiplier } from "./ledger";
import type { Platform } from "./betTypes";
```

```ts
/** Exact Flex EV by enumerating all 2^n outcomes against the partial-payout tiers.
 * Assumes independent legs — the correlation haircut is not applied here (a haircut on
 * the all-hit prob has no defined redistribution across tiers). n <= 8, so <= 256 terms. */
export function flexSlipEV(
  platform: Platform, stake: number, entryMultiplier: number,
  probs: number[], legMultipliers: number[],
): number {
  const n = probs.length;
  let expectedReturn = 0;
  for (let mask = 0; mask < 1 << n; mask++) {
    let pOutcome = 1, hits = 0, surviving = 1;
    for (let i = 0; i < n; i++) {
      const hit = ((mask >> i) & 1) === 1;
      pOutcome *= hit ? probs[i] : 1 - probs[i];
      if (hit) { hits++; surviving *= legMultipliers[i] || 1; }
    }
    const mult = hits === n ? entryMultiplier
      : flexReturnMultiplier(platform, n, hits, surviving) ?? 0;
    expectedReturn += pOutcome * mult;
  }
  return stake * expectedReturn - stake;
}
```

- [ ] **Step 5: Wire into `Builder.tsx`**

Import `flexSlipEV`. Replace the `ev` computation (line ~45):

```ts
  const ev = multiplier <= 0 ? 0
    : playType === "Flex"
      ? flexSlipEV(platform, stake, multiplier, selected.map((l) => l.prob),
                   selected.map((l) => l.byPlatform[platform]?.multiplier ?? 1))
      : slipEV(stake, multiplier, winP);
```

Hide the Kelly row for Flex — wrap the existing suggested-stake block condition (line ~117): change `{selected.length > 0 && (` to `{selected.length > 0 && playType !== "Flex" && (` and add after it:

```tsx
        {selected.length > 0 && playType === "Flex" && (
          <div className="mb-3 text-xs text-neutral-600">Kelly sizing is Power/single-only — Flex tiers need a multi-outcome Kelly.</div>
        )}
```

Update the EV stat label (line ~115) to reflect that Flex EV is tier-exact: `label={playType === "Flex" ? "EV (tiers, indep.)" : "EV (info)"}`.

- [ ] **Step 6: Run all + commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit`
Expected: ALL PASS.

```bash
git add dashboard/lib/ledger.ts dashboard/lib/slipBuilder.ts dashboard/components/Builder.tsx dashboard/__tests__/ledger.test.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): exact Flex EV over partial-payout tiers; Kelly stays Power-only"
```

---

### Task 14: Bankroll persistence + picks refresh in the Builder

Bankroll resets to $1,000 on every reload (Kelly sizing depends on it), and picks load once on mount — if you log picks after opening the tab you must reload the page. Close PR-5 after this.

**Files:**
- Modify: `dashboard/components/Builder.tsx`

**Interfaces:**
- Consumes: browser `localStorage` (key `edge.bankroll`), existing `/api/picks` fetch.

- [ ] **Step 1: Implement (UI-only — no unit test; component layer has no test harness in this repo. Manual verification below.)**

In `Builder.tsx`, replace the picks-loading `useEffect` (lines 24–28) with a reusable loader + bankroll persistence:

```ts
  async function loadPicks() {
    try {
      const r = await fetch("/api/picks", { cache: "no-store" });
      const j = await r.json();
      setPicks(j.picks ?? []); setPicksError(j.error ?? null);
    } catch (e) { setPicksError(String(e)); }
  }
  useEffect(() => { void loadPicks(); }, []);
  useEffect(() => {
    const v = Number(localStorage.getItem("edge.bankroll"));
    if (Number.isFinite(v) && v > 0) setBankroll(v);
  }, []);
  useEffect(() => { localStorage.setItem("edge.bankroll", String(bankroll)); }, [bankroll]);
```

Add a refresh button next to the "Focus picks" heading (line ~99):

```tsx
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs uppercase tracking-wide text-neutral-500">Focus picks</span>
            <button onClick={() => void loadPicks()} className="text-xs text-neutral-500 hover:text-neutral-300">refresh picks</button>
          </div>
```

- [ ] **Step 2: Verify + commit + open PR-5**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — all pass.
Manual check: `cd dashboard` then `npx next dev`, open http://localhost:3000 → Builder tab → set bank to 750 → reload → still 750; "refresh picks" refetches (network tab). Stop the dev server.

```bash
git add dashboard/components/Builder.tsx
git commit -m "feat(builder): persist bankroll to localStorage; picks refresh button"
git push -u origin feat/slip-math
gh pr create --title "feat(builder): slip math — team-aware correlation, exact Flex EV, bankroll persistence" --body "Direction-aware haircuts + anti-correlation warnings, tier-exact Flex EV (Kelly stays Power-only), bankroll persists across reloads, picks refresh button."
```

---

### Task 15: Airtable pagination for the Ledger (PR-6)

`listBets` fetches one page (`pageSize=100`) — after 100 slips, `summarizeLedger` silently computes lifetime ROI (the project's one true metric) from a truncated sample. Follow Airtable's `offset` cursor to exhaustion.

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (`listBets`)
- Test: `dashboard/__tests__/airtableServer.test.ts`

**Interfaces:**
- Consumes: Airtable list API — response `{ records: [...], offset?: string }`; pass `offset` back as a query param until absent.
- Produces: `listBets` same signature, now returns ALL records.

- [ ] **Step 1: Create the PR-6 branch**

```bash
git checkout main
git pull
git checkout -b perf/board-and-pagination
```

- [ ] **Step 2: Write the failing test**

Add to `dashboard/__tests__/airtableServer.test.ts`, following that file's existing mock-`fetchImpl` + `env` injection pattern. If the file has no shared env fixture, define one inline:

```ts
  const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "b", AIRTABLE_BETS_TABLE_ID: "t" };

  it("listBets follows the offset cursor across pages", async () => {
    const rec = (id: string) => ({ id, fields: { Date: "2026-07-01", Platform: "Underdog", "Play Type": "Power",
      Size: 2, Legs: "[]", Stake: 10, Multiplier: 3, "Potential Payout": 30, Result: "Pending" } });
    const pages = [
      { records: [rec("r1"), rec("r2")], offset: "cursor123" },
      { records: [rec("r3")] },
    ];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const slips = await listBets({ fetchImpl, env });
    expect(slips).toHaveLength(3);
    expect(urls[1]).toContain("offset=cursor123");
  });
```

- [ ] **Step 3: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/airtableServer.test.ts`
Expected: FAIL (2 slips returned, second page never requested).

- [ ] **Step 4: Implement**

Replace `listBets` in `dashboard/lib/airtableServer.ts`:

```ts
export async function listBets(o: Opts = {}): Promise<Slip[]> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const out: Slip[] = [];
  let offset: string | undefined;
  do {
    // Airtable caps pages at 100 records; follow the offset cursor so the ledger —
    // and the lifetime ROI computed from it — never silently truncates.
    const url = `${baseUrl(e)}?pageSize=100&sort%5B0%5D%5Bfield%5D=Date&sort%5B0%5D%5Bdirection%5D=desc`
      + (offset ? `&offset=${encodeURIComponent(offset)}` : "");
    const data = await call(url, { method: "GET" }, e, fetchImpl) as { records?: Rec[]; offset?: string };
    out.push(...(data.records ?? []).map(fieldsToSlip));
    offset = data.offset;
  } while (offset);
  return out;
}
```

- [ ] **Step 5: Run to verify pass, then commit**

Run: `cd dashboard` then `npx vitest run __tests__/airtableServer.test.ts`
Expected: PASS.

```bash
git add dashboard/lib/airtableServer.ts dashboard/__tests__/airtableServer.test.ts
git commit -m "fix(ledger): paginate listBets — lifetime ROI must not truncate at 100 slips"
```

---

### Task 16: Server-side date filter + pagination for picks

`listTodaysPicks` grabs the 100 most-recent records and filters by date in JS — a >100-pick day truncates, and every request hauls history it discards. Filter with `filterByFormula` on `Game Date` and paginate.

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (`listTodaysPicks`)
- Test: `dashboard/__tests__/picksServer.test.ts`

**Interfaces:**
- Produces: same signature `listTodaysPicks(today: string, o?)`. Request now carries `filterByFormula={Game Date}='<today>'` (URL-encoded) and follows `offset`. Keep the client-side `game_date === today` filter as belt-and-braces.

- [ ] **Step 1: Write the failing test**

Add to `dashboard/__tests__/picksServer.test.ts` (reuse its env/mock pattern; if no shared env fixture exists, define one inline):

```ts
  const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "b", AIRTABLE_PICKS_TABLE_ID: "t" };

  it("filters by Game Date server-side and follows the offset cursor", async () => {
    const rec = (player: string) => ({ fields: { Player: player, "Prop Type": "Hits", Line: 1.5,
      Direction: "Over", "Confidence %": 60, "Game Date": "2026-07-01", Result: "Pending" } });
    const pages = [
      { records: [rec("A")], offset: "cur1" },
      { records: [rec("B")] },
    ];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const picks = await listTodaysPicks("2026-07-01", { fetchImpl, env });
    expect(picks).toHaveLength(2);
    expect(decodeURIComponent(urls[0])).toContain("{Game Date}='2026-07-01'");
    expect(urls[1]).toContain("offset=cur1");
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/picksServer.test.ts`
Expected: FAIL (no filterByFormula in URL, only page 1 fetched).

- [ ] **Step 3: Implement**

Replace `listTodaysPicks`:

```ts
export async function listTodaysPicks(
  today: string, o: { fetchImpl?: typeof fetch; env?: PicksEnv } = {},
): Promise<SkillPick[]> {
  const e = cfgPicks(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const out: SkillPick[] = [];
  let offset: string | undefined;
  const formula = encodeURIComponent(`{Game Date}='${today}'`);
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
  return out.filter((p) => p.game_date === today);   // belt-and-braces
}
```

(The `sort` param is dropped — order is irrelevant once the server filters to one day.)

- [ ] **Step 4: Run all, commit**

Run: `cd dashboard` then `npx vitest run`
Expected: ALL PASS (update any existing `listTodaysPicks` test that asserted the old URL shape: it should now expect `filterByFormula` instead of the `Pick Date` sort).

```bash
git add dashboard/lib/airtableServer.ts dashboard/__tests__/picksServer.test.ts
git commit -m "fix(picks): server-side Game Date filter + pagination"
```

---

### Task 17: Slim the board payload (1.59 MB → ~0.3 MB)

`page.tsx` serializes all 1,877 props — ~1,600 of them non-projectable rows of nulls — into the HTML **and** the RSC hydration payload on every request. Drop non-projectable entries server-side; `MetricStrip` already reads `source_counts` for the Sourced/Rated tiles, and the board tab's unrated rows carry no decision value.

**Files:**
- Modify: `dashboard/lib/board.ts` (add `slimBoard`)
- Modify: `dashboard/app/page.tsx`
- Test: `dashboard/__tests__/board.test.ts`

**Interfaces:**
- Produces: `export function slimBoard(board: Board): Board` — same envelope, `props` filtered to `projectable`. `source_counts` untouched (tiles stay correct). Note: `ViewToggle`'s board count and the `ratedOnly` filter now describe rated props only — acceptable and honest.

- [ ] **Step 1: Write the failing test**

Add to `dashboard/__tests__/board.test.ts` (import `slimBoard`; reuse the file's board fixture or the committed `fixtures/sample_board.json`):

```ts
  it("slimBoard drops non-projectable props but keeps the envelope and counts", () => {
    const board = {
      schema_version: 2, generated_at: "t", season: 2026, slate: {},
      source_counts: { merged_deduped: 3, projectable: 1, in_focus: 1 },
      props: [
        { id: "a", projectable: true } as never,
        { id: "b", projectable: false } as never,
        { id: "c", projectable: false } as never,
      ],
    };
    const slim = slimBoard(board as never);
    expect(slim.props.map((p) => p.id)).toEqual(["a"]);
    expect(slim.source_counts.merged_deduped).toBe(3);   // tiles still show the full funnel
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/board.test.ts`
Expected: FAIL (`slimBoard` not exported).

- [ ] **Step 3: Implement**

In `dashboard/lib/board.ts`:

```ts
/** Drop non-projectable entries before shipping to the client. They're ~85% of the
 * board but carry only a skip_reason; serializing them into the HTML + RSC payload
 * cost ~1.3 MB/request. MetricStrip reads source_counts, so the funnel tiles survive. */
export function slimBoard(board: Board): Board {
  return { ...board, props: board.props.filter((p) => p.projectable) };
}
```

In `dashboard/app/page.tsx`:

```tsx
import { loadBoard, slimBoard } from "@/lib/board";
import { DashboardShell } from "@/components/DashboardShell";

export const dynamic = "force-dynamic"; // always read the latest board

export default async function Page() {
  const { board, live } = await loadBoard();
  return <DashboardShell board={slimBoard(board)} live={live} />;
}
```

- [ ] **Step 4: Run all, verify size locally, commit, open PR-6**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — all pass.
Manual size check: `npx next build` then `npx next start`, and in another shell `curl -s http://localhost:3000 | wc -c` — expect well under 500 KB with the live Blob board (vs 1.59 MB before). Stop the server.

```bash
git add dashboard/lib/board.ts dashboard/app/page.tsx dashboard/__tests__/board.test.ts
git commit -m "perf(board): ship only projectable props to the client (~80% payload cut)"
git push -u origin perf/board-and-pagination
gh pr create --title "perf: board payload + Airtable pagination" --body "slimBoard drops non-projectable entries from the RSC payload; listBets and listTodaysPicks paginate (ROI must never truncate at 100 records); picks filter server-side by Game Date."
```

---

### Task 18: Housekeeping — gitignore, tracked db, season constant, doc drift (PR-7)

**Files:**
- Modify: `.gitignore`
- Modify: `edge/scan.py` (SEASON)
- Modify: `.github/workflows/settle.yml` (stale comment)
- Modify: `docs/the-edge-runbook.md` (stale Flex note)
- Test: `tests/test_scan.py`

- [ ] **Step 1: Branch; untrack the SQLite db and ignore local artifacts**

```bash
git checkout main
git pull
git checkout -b chore/housekeeping
git rm --cached dashboard/ruvector.db
```

Append to `.gitignore`:

```
# local tool state / build artifacts — never track
ruvector.db
dashboard/ruvector.db
*.tsbuildinfo
.playwright-mcp/
.claude-flow/
.swarm/
.mcp.json
board.json
```

```bash
git add .gitignore
git commit -m "chore: untrack ruvector.db; ignore local tool state and build artifacts"
```

- [ ] **Step 2: Failing test for a date-derived season**

Add to `tests/test_scan.py`:

```python
def test_season_tracks_the_current_year():
    from datetime import datetime
    from edge.scan import SEASON
    assert SEASON == datetime.now().year   # ET vs local can't differ by a year mid-season
```

Run: `python -m pytest tests/test_scan.py -q` — PASSES today only because it's 2026; the implementation change below is the point (a hardcoded 2026 fails this test next January).

- [ ] **Step 3: Derive SEASON in `edge/scan.py`**

Replace `SEASON = 2026` with:

```python
def _current_season():
    """MLB seasons live inside one calendar year; ET guards the late-night UTC edge."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).year
    except Exception:
        return datetime.now(timezone.utc).year


SEASON = _current_season()
```

Run: `python -m pytest tests/ -q` — ALL PASS.

```bash
git add edge/scan.py tests/test_scan.py
git commit -m "fix(scan): derive SEASON from the current ET year"
```

- [ ] **Step 4: Fix the settlement doc drift**

Code truth (`edge/settle_run.py`, `edge/ledger.py`): PP Flex partials settle automatically from the flat table; UD partials scale by surviving legs. Two stale docs say otherwise.

In `.github/workflows/settle.yml`, replace the header comment lines 5–6 (`... Flex partials are left Pending for manual settlement until the per-platform Flex partial-payout rows are verified.`) with:

```yaml
# writes back Win/Loss/Partial + P/L (Settled By = auto). Flex partials settle
# automatically (PrizePicks flat table; Underdog miss-tier x surviving legs).
```

In `docs/the-edge-runbook.md`, replace the "Manual fallback" bullet (lines 54–55) with:

```markdown
- **Manual fallback:** the Ledger's **W / P / L** buttons cover anything the auto-settler
  skips (box score never posted, odd prop type). Power, Flex (including partials), and
  single-bets all auto-settle.
```

```bash
git add .github/workflows/settle.yml docs/the-edge-runbook.md
git commit -m "docs: settle comments match the code — Flex partials auto-settle"
```

- [ ] **Step 5: Open + merge PR-7**

```bash
git push -u origin chore/housekeeping
gh pr create --title "chore: housekeeping — gitignore, season derivation, settle doc drift" --body "Untracks ruvector.db, ignores local tool state, derives SEASON from the ET year, aligns settle docs with the code."
```

---

### Task 19: Final verification + deploy (manual gate)

- [ ] **Step 1: After all PRs merge, full green check on `main`**

```bash
git checkout main
git pull
python -m pytest tests/ -q
```

Then: `cd dashboard`, `npx vitest run`, `npx tsc --noEmit`, `npx next build`.
Expected: 148+ Python pass, 54+ Vitest pass, tsc clean, build clean.

- [ ] **Step 2: MANUAL — deploy (needs explicit per-session OK per project rule)**

```bash
cd dashboard
npx vercel --prod --yes
```

- [ ] **Step 3: Post-deploy smoke checks**

- `curl -s -o NUL -w "%{http_code}" https://dashboard-beige-phi-85.vercel.app/api/bets` → **401** (auth live; if 200, Task 6 Step 7 env vars are missing — fix immediately).
- Browser: log in with DASH_USER/DASH_PASS → board renders; "Export focus" (lines OFF) → pasted JSON has **no** `prob_over`, `lean`, `over`, `over_count`, or `over_rate_vs_current_line` keys.
- Builder: legs show; picking a Flex play hides the Kelly row and shows tier EV; bankroll survives a reload.
- HTML size: `curl -su user:pass https://dashboard-beige-phi-85.vercel.app/ | wc -c` well under 500 KB.

- [ ] **Step 4: Remind the user of the two manual artifacts**

1. Upload `the-edge.skill` (v3.0.1) via Claude Desktop's skill UI and confirm the banner.
2. Vercel env `DASH_USER`/`DASH_PASS` set (Task 6 Step 7) — verified by the 401 above.

---

## Explicitly out of scope (deferred until calibration data exists)

Platoon (vs-L/R) splits, lineup-slot-aware `expected_pa`, weather in the projector, bullpen-adjusted hitter props, bankroll auto-derived from ledger P/L, multi-outcome Flex Kelly, auto-deploy pipeline. Revisit after the first ~50 decided picks say where the model actually misses.
