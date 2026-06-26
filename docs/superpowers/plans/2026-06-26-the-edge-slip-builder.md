# Slip Builder (Build ③) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Builder" dashboard tab that assembles real-money DFS slips from board focus legs overlaid with the skill's Confidence (read from the Airtable Picks table), surfacing correlation, cross-book routing, and an informational EV readout, then hands the chosen slip to the existing Ledger.

**Architecture:** A read-only `GET /api/picks` exposes today's skill picks from Airtable. Pure functions in `lib/slipBuilder.ts` join board props with those picks, group same-game legs (correlation), compute a correlation-adjusted all-hit probability + EV, and produce a cross-book route plan. A `Builder.tsx` client component drives it and reuses the existing `POST /api/bets` write path — no new storage.

**Tech Stack:** Next.js 14 App Router (route handlers), TypeScript, React 18, Vitest. Airtable via native `fetch` in a `server-only` module. Reuses `lib/ledger.ts` payout tables and `lib/betTypes.ts`.

## Global Constraints

- Route handlers set `export const runtime = "nodejs"` and `export const dynamic = "force-dynamic"`.
- `lib/airtableServer.ts` starts with `import "server-only"`; `AIRTABLE_API_KEY` never reaches client code.
- Vitest importing any `server-only` module must add `vi.mock("server-only", () => ({}))` at the top.
- Airtable Picks table: base `appZnLemex9T5mqfj`, table `tblOW46BXyD7XyNlF`. Read by field NAME.
- Probability per leg = `confidence/100`; fallback to board `projection.prob_over` when no logged pick. EV is **informational only** (Confidence is not calibration-validated).
- Correlation = flag + one adjustable haircut (an approximation, not a fitted model). Default haircut `0.9`.
- Reuse `POST /api/bets` for the write path; do NOT add a new storage shape.
- Do NOT add a `Co-Authored-By` trailer to commits.
- All work on branch `feat/slip-builder`.

---

### Task 1: Picks read — `Pick` type, server read, and `GET /api/picks`

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (add `Pick`, `normDir`, `fieldsToPick`, `listTodaysPicks`, picks env)
- Create: `dashboard/app/api/picks/route.ts`
- Test: `dashboard/__tests__/picksServer.test.ts`

**Interfaces:**
- Consumes: existing `call`, `cfg` patterns in `airtableServer.ts`.
- Produces:
  - `interface Pick { player: string; prop_type: string; line: number; direction: "over" | "under"; confidence: number | null; team: string | null; opponent: string | null; game_date: string; result: string }`
  - `normDir(s: string): "over" | "under"`
  - `fieldsToPick(rec: { fields: Record<string, unknown> }): Pick`
  - `listTodaysPicks(today: string, o?: { fetchImpl?: typeof fetch; env?: PicksEnv }): Promise<Pick[]>`

- [ ] **Step 1: Write the failing test**

```ts
// dashboard/__tests__/picksServer.test.ts
import { describe, it, expect, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { normDir, fieldsToPick, listTodaysPicks } from "@/lib/airtableServer";

const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "appX", AIRTABLE_PICKS_TABLE_ID: "tblP" };

function fakeFetch(body: unknown) {
  return vi.fn(async () => ({ ok: true, status: 200, json: async () => body })) as unknown as typeof fetch;
}

describe("picks read", () => {
  it("normDir normalizes any casing/word", () => {
    expect(normDir("Over")).toBe("over");
    expect(normDir("OVER")).toBe("over");
    expect(normDir("under")).toBe("under");
    expect(normDir("UNDER")).toBe("under");
  });
  it("fieldsToPick maps fields and keeps null confidence", () => {
    const p = fieldsToPick({ fields: { Player: "A", "Prop Type": "Strikeouts", Line: 6.5,
      Direction: "OVER", "Confidence %": 64, Team: "DET", Opponent: "CLE",
      "Game Date": "2026-06-26", Result: "Pending" } });
    expect(p).toEqual({ player: "A", prop_type: "Strikeouts", line: 6.5, direction: "over",
      confidence: 64, team: "DET", opponent: "CLE", game_date: "2026-06-26", result: "Pending" });
    const q = fieldsToPick({ fields: { Player: "B" } });
    expect(q.confidence).toBe(null);
  });
  it("listTodaysPicks GETs the Picks table and filters to today's game date", async () => {
    const f = fakeFetch({ records: [
      { id: "rec1", fields: { Player: "A", "Prop Type": "Hits", Line: 1.5, Direction: "Over", "Confidence %": 61, "Game Date": "2026-06-26" } },
      { id: "rec2", fields: { Player: "B", "Prop Type": "Hits", Line: 1.5, Direction: "Over", "Game Date": "2026-06-25" } },
    ] });
    const out = await listTodaysPicks("2026-06-26", { fetchImpl: f, env });
    const [url] = (f as unknown as { mock: { calls: [string][] } }).mock.calls[0];
    expect(url).toContain("appX/tblP");
    expect(out).toHaveLength(1);
    expect(out[0].player).toBe("A");
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/picksServer.test.ts`
Expected: FAIL — `normDir`/`fieldsToPick`/`listTodaysPicks` not exported.

- [ ] **Step 3: Add the picks read to `lib/airtableServer.ts`**

Append to `dashboard/lib/airtableServer.ts` (after the existing exports):

```ts
// --- Picks table (read-only, for the Slip Builder) ---------------------------
const PICKS_TABLE_DEFAULT = "tblOW46BXyD7XyNlF";

interface PicksEnv { AIRTABLE_API_KEY: string; AIRTABLE_BASE_ID: string; AIRTABLE_PICKS_TABLE_ID: string; }

function cfgPicks(env?: PicksEnv): PicksEnv {
  const e = env ?? {
    AIRTABLE_API_KEY: process.env.AIRTABLE_API_KEY!,
    AIRTABLE_BASE_ID: process.env.AIRTABLE_BASE_ID!,
    AIRTABLE_PICKS_TABLE_ID: process.env.AIRTABLE_PICKS_TABLE_ID || PICKS_TABLE_DEFAULT,
  };
  if (!e.AIRTABLE_API_KEY || !e.AIRTABLE_BASE_ID) throw new Error("airtable env not configured");
  return e;
}

export interface Pick {
  player: string; prop_type: string; line: number; direction: "over" | "under";
  confidence: number | null; team: string | null; opponent: string | null;
  game_date: string; result: string;
}

export function normDir(s: string): "over" | "under" {
  return String(s).toLowerCase().startsWith("u") ? "under" : "over";
}

export function fieldsToPick(rec: { fields: Record<string, unknown> }): Pick {
  const f = rec.fields;
  const conf = f["Confidence %"];
  return {
    player: String(f["Player"] ?? ""),
    prop_type: String(f["Prop Type"] ?? ""),
    line: Number(f["Line"] ?? 0),
    direction: normDir(String(f["Direction"] ?? "over")),
    confidence: conf === undefined || conf === null ? null : Number(conf),
    team: f["Team"] != null ? String(f["Team"]) : null,
    opponent: f["Opponent"] != null ? String(f["Opponent"]) : null,
    game_date: String(f["Game Date"] ?? ""),
    result: String(f["Result"] ?? "Pending"),
  };
}

export async function listTodaysPicks(
  today: string, o: { fetchImpl?: typeof fetch; env?: PicksEnv } = {},
): Promise<Pick[]> {
  const e = cfgPicks(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const url = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${e.AIRTABLE_PICKS_TABLE_ID}`
    + `?pageSize=100&sort%5B0%5D%5Bfield%5D=Pick%20Date&sort%5B0%5D%5Bdirection%5D=desc`;
  const res = await fetchImpl(url, { method: "GET", headers: { Authorization: `Bearer ${e.AIRTABLE_API_KEY}` } });
  if (!res.ok) throw new Error(`airtable ${res.status}`);
  const data = await res.json();
  return ((data as { records?: { fields: Record<string, unknown> }[] }).records ?? [])
    .map(fieldsToPick)
    .filter((p) => p.game_date === today);
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/picksServer.test.ts`
Expected: PASS (3 tests).

- [ ] **Step 5: Create the route**

```ts
// dashboard/app/api/picks/route.ts
import { NextResponse } from "next/server";
import { listTodaysPicks } from "@/lib/airtableServer";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

export async function GET() {
  const today = new Date().toISOString().slice(0, 10);
  try {
    return NextResponse.json({ picks: await listTodaysPicks(today) });
  } catch (e) {
    return NextResponse.json({ picks: [], error: String(e) }, { status: 200 });
  }
}
```

Note: errors return `{ picks: [] }` (status 200) so a logging gap or missing env degrades to "no picks" rather than breaking the Builder.

- [ ] **Step 6: Typecheck + commit**

Run: `cd dashboard && npx tsc --noEmit`
Expected: clean.

```bash
git add dashboard/lib/airtableServer.ts dashboard/app/api/picks/route.ts dashboard/__tests__/picksServer.test.ts
git commit -m "feat(builder): read today's skill picks from Airtable"
```

---

### Task 2: `slipBuilder.ts` core — leg join, correlation, all-hit prob, EV

**Files:**
- Create: `dashboard/lib/slipBuilder.ts`
- Test: `dashboard/__tests__/slipBuilder.test.ts`

**Interfaces:**
- Consumes: `Prop` from `@/lib/types`; `Pick` from `@/lib/airtableServer`; `PlatformEdge` from `@/lib/types`.
- Produces:
  - `interface BuilderLeg { player; team: string|null; opponent: string|null; prop_type; line: number; side: "over"|"under"; confidence: number|null; prob: number; hasLoggedPick: boolean; byPlatform: Record<string, PlatformEdge>; bestPlatform: string|null; american: number|null }`
  - `buildLegs(props: Prop[], picks: Pick[]): BuilderLeg[]`
  - `gameKey(leg: { team: string|null; opponent: string|null }): string`
  - `correlationGroups(legs: BuilderLeg[]): BuilderLeg[][]`
  - `allHitProb(legs: BuilderLeg[], haircut?: number): number`
  - `slipEV(stake: number, multiplier: number, allHitProb: number): number`

- [ ] **Step 1: Write the failing test**

```ts
// dashboard/__tests__/slipBuilder.test.ts
import { describe, it, expect } from "vitest";
import { buildLegs, gameKey, correlationGroups, allHitProb, slipEV } from "@/lib/slipBuilder";
import type { Prop } from "@/lib/types";
import type { Pick } from "@/lib/airtableServer";

function prop(o: Partial<Prop> & { player: string; prop_type: string; line: number }): Prop {
  return {
    id: `${o.player}-${o.prop_type}-${o.line}`, player: o.player, player_id: null,
    team: o.team ?? "DET", opponent: o.opponent ?? "CLE", venue: null,
    prop_type: o.prop_type, line: o.line, book: null, projectable: true, in_focus: true,
    rank: 1, prerank_score: null,
    projection: { mu: 0, prob_over: o.projection?.prob_over ?? 0.6, variance_class: "med", lean: "OVER" },
    inputs: null, recent_form: null, splits: null, opponent_context: null, conditions: null,
    line_history: [], data_gaps: [], skip_reason: null,
    edge: o.edge ?? { my_p: 0.6, side: "over",
      best: { platform: "Underdog", breakeven: 0.5, edge: 0.1, source: "underdog_real", american: -120, multiplier: 1.08 },
      by_platform: { Underdog: { breakeven: 0.5, edge: 0.1, source: "underdog_real", american: -120, multiplier: 1.08 } } },
  } as Prop;
}

const pick = (player: string, prop_type: string, line: number, confidence: number, team = "DET", opponent = "CLE"): Pick =>
  ({ player, prop_type, line, direction: "over", confidence, team, opponent, game_date: "2026-06-26", result: "Pending" });

describe("buildLegs", () => {
  it("overlays confidence onto focus legs and flags un-logged ones", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 64)]);
    const a = legs.find((l) => l.player === "A")!;
    const b = legs.find((l) => l.player === "B")!;
    expect(a.confidence).toBe(64);
    expect(a.prob).toBeCloseTo(0.64, 4);
    expect(a.hasLoggedPick).toBe(true);
    expect(b.confidence).toBe(null);
    expect(b.hasLoggedPick).toBe(false);
    expect(b.prob).toBeCloseTo(0.6, 4);   // board prob_over fallback
    expect(a.bestPlatform).toBe("Underdog");
  });
  it("skips props with no edge", () => {
    const noEdge = prop({ player: "C", prop_type: "Hits", line: 1.5 });
    (noEdge as { edge: unknown }).edge = null;
    expect(buildLegs([noEdge], [])).toHaveLength(0);
  });
});

describe("correlation", () => {
  it("gameKey is order-independent", () => {
    expect(gameKey({ team: "DET", opponent: "CLE" })).toBe(gameKey({ team: "CLE", opponent: "DET" }));
  });
  it("groups same-game legs (>=2) only", () => {
    const props = [
      prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
      prop({ player: "B", prop_type: "Hits", line: 1.5, team: "CLE", opponent: "DET" }),
      prop({ player: "C", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" }),
    ];
    const groups = correlationGroups(buildLegs(props, []));
    expect(groups).toHaveLength(1);
    expect(groups[0]).toHaveLength(2);
  });
});

describe("allHitProb + EV", () => {
  it("independent legs multiply", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "C", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60, "DET", "CLE"), pick("C", "Hits", 1.5, 50, "NYY", "BOS")]);
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.6 * 0.5, 4);  // no same-game pair -> no haircut
  });
  it("applies one haircut per extra same-game leg", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "B", prop_type: "Runs", line: 0.5, team: "CLE", opponent: "DET" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60, "DET", "CLE"), pick("B", "Runs", 0.5, 50, "CLE", "DET")]);
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.6 * 0.5 * 0.9, 4);  // 2 same-game legs -> 1 haircut
  });
  it("slipEV = allHitProb*payout - stake", () => {
    expect(slipEV(20, 3.5, 0.5)).toBeCloseTo(0.5 * 20 * 3.5 - 20, 4);  // = +15
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/slipBuilder.test.ts`
Expected: FAIL — module `@/lib/slipBuilder` not found.

- [ ] **Step 3: Implement `lib/slipBuilder.ts` (core half)**

```ts
// dashboard/lib/slipBuilder.ts
import type { Prop, PlatformEdge } from "./types";
import type { Pick } from "./airtableServer";

export interface BuilderLeg {
  player: string;
  team: string | null;
  opponent: string | null;
  prop_type: string;
  line: number;
  side: "over" | "under";
  confidence: number | null;      // skill Confidence % (null if no logged pick)
  prob: number;                   // P(hit) in [0,1]
  hasLoggedPick: boolean;
  byPlatform: Record<string, PlatformEdge>;
  bestPlatform: string | null;
  american: number | null;
}

const pickKey = (player: string, prop_type: string, line: number) =>
  `${player.toLowerCase().trim()}|${prop_type.toLowerCase().trim()}|${line}`;

export function buildLegs(props: Prop[], picks: Pick[]): BuilderLeg[] {
  const byKey = new Map(picks.map((p) => [pickKey(p.player, p.prop_type, p.line), p]));
  const legs: BuilderLeg[] = [];
  for (const p of props) {
    const e = p.edge;
    if (!e || !e.best) continue;
    const pk = byKey.get(pickKey(p.player, p.prop_type, p.line));
    const confidence = pk?.confidence ?? null;
    const prob = confidence != null ? confidence / 100 : (p.projection?.prob_over ?? e.my_p);
    legs.push({
      player: p.player, team: p.team, opponent: p.opponent,
      prop_type: p.prop_type, line: p.line, side: e.side,
      confidence, prob, hasLoggedPick: pk != null,
      byPlatform: e.by_platform, bestPlatform: e.best.platform, american: e.best.american,
    });
  }
  return legs;
}

export function gameKey(leg: { team: string | null; opponent: string | null }): string {
  return [leg.team ?? "?", leg.opponent ?? "?"].map((s) => s.toUpperCase()).sort().join("@");
}

export function correlationGroups(legs: BuilderLeg[]): BuilderLeg[][] {
  const by = new Map<string, BuilderLeg[]>();
  for (const l of legs) {
    const k = gameKey(l);
    (by.get(k) ?? by.set(k, []).get(k)!).push(l);
  }
  return [...by.values()].filter((g) => g.length >= 2);
}

/** Conservative correlation-adjusted joint hit probability for a Power slip:
 * product of per-leg P(hit), reduced by `haircut` once per EXTRA same-game leg.
 * An approximation — flags correlation risk; not a fitted joint model. */
export function allHitProb(legs: BuilderLeg[], haircut = 0.9): number {
  let p = legs.reduce((acc, l) => acc * l.prob, 1);
  for (const group of correlationGroups(legs)) p *= Math.pow(haircut, group.length - 1);
  return p;
}

export function slipEV(stake: number, multiplier: number, allHit: number): number {
  return allHit * (stake * multiplier) - stake;
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/slipBuilder.test.ts`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/slipBuilder.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): leg join, correlation grouping, all-hit prob + EV"
```

---

### Task 3: `slipBuilder.ts` routing — best book + route plan

**Files:**
- Modify: `dashboard/lib/slipBuilder.ts` (add `SINGLE_BET_BOOKS`, `bestBook`, `routePlan`)
- Test: `dashboard/__tests__/slipBuilder.test.ts` (append)

**Interfaces:**
- Produces:
  - `bestBook(leg: BuilderLeg): string | null` (returns `leg.bestPlatform`)
  - `interface RoutePlan { byBook: Record<string, BuilderLeg[]>; singles: BuilderLeg[] }`
  - `routePlan(legs: BuilderLeg[]): RoutePlan`

- [ ] **Step 1: Write the failing test (append to `slipBuilder.test.ts`)**

```ts
import { bestBook, routePlan } from "@/lib/slipBuilder";

describe("routing", () => {
  function legOn(player: string, platform: string): import("@/lib/slipBuilder").BuilderLeg {
    return { player, team: "DET", opponent: "CLE", prop_type: "Hits", line: 1.5, side: "over",
      confidence: 60, prob: 0.6, hasLoggedPick: true,
      byPlatform: {}, bestPlatform: platform, american: -120 };
  }
  it("bestBook returns the leg's best platform", () => {
    expect(bestBook(legOn("A", "Underdog"))).toBe("Underdog");
  });
  it("routePlan groups legs by book and splits out single-bet books", () => {
    const plan = routePlan([legOn("A", "Underdog"), legOn("B", "Underdog"), legOn("C", "PrizePicks"), legOn("D", "Fliff")]);
    expect(plan.byBook["Underdog"]).toHaveLength(2);
    expect(plan.byBook["PrizePicks"]).toHaveLength(1);
    expect(plan.singles.map((l) => l.player)).toEqual(["D"]);   // Fliff -> single-bet book
    expect(plan.byBook["Fliff"]).toBeUndefined();
  });
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/slipBuilder.test.ts`
Expected: FAIL — `bestBook`/`routePlan` not exported.

- [ ] **Step 3: Append to `lib/slipBuilder.ts`**

```ts
export const SINGLE_BET_BOOKS = new Set(["Fliff", "Rebet", "Onyx"]);

export function bestBook(leg: BuilderLeg): string | null {
  return leg.bestPlatform;
}

export interface RoutePlan {
  byBook: Record<string, BuilderLeg[]>;   // legs grouped by best DFS book
  singles: BuilderLeg[];                   // legs whose best book is a single-bet book
}

export function routePlan(legs: BuilderLeg[]): RoutePlan {
  const byBook: Record<string, BuilderLeg[]> = {};
  const singles: BuilderLeg[] = [];
  for (const l of legs) {
    const book = bestBook(l);
    if (book && SINGLE_BET_BOOKS.has(book)) { singles.push(l); continue; }
    const key = book ?? "Unknown";
    (byBook[key] ??= []).push(l);
  }
  return { byBook, singles };
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/slipBuilder.test.ts`
Expected: PASS (all slipBuilder tests).

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/slipBuilder.ts dashboard/__tests__/slipBuilder.test.ts
git commit -m "feat(builder): cross-book route plan + single-bet split"
```

---

### Task 4: Builder tab — component + wiring

**Files:**
- Create: `dashboard/components/Builder.tsx`
- Modify: `dashboard/components/ViewToggle.tsx` (add `"builder"` to `View` + a tab)
- Modify: `dashboard/components/DashboardShell.tsx` (import + render Builder under `view === "builder"`)

**Interfaces:**
- Consumes: `buildLegs`, `correlationGroups`, `allHitProb`, `slipEV`, `routePlan` from `@/lib/slipBuilder`; `multiplierFor`, `potentialPayout` from `@/lib/ledger`; `fmtMoney`, `fmtSignedMoney`, `fmtPct` from `@/lib/format`; `GET /api/picks`; `POST /api/bets`.

- [ ] **Step 1: Create `components/Builder.tsx`**

```tsx
"use client";
import { useEffect, useMemo, useState } from "react";
import type { Prop } from "@/lib/types";
import type { Pick } from "@/lib/airtableServer";
import type { Platform, PlayType } from "@/lib/betTypes";
import { buildLegs, correlationGroups, allHitProb, slipEV, routePlan, gameKey, type BuilderLeg } from "@/lib/slipBuilder";
import { multiplierFor, potentialPayout } from "@/lib/ledger";
import { fmtMoney, fmtSignedMoney, fmtPct } from "@/lib/format";

const PLATFORMS: Platform[] = ["PrizePicks", "Underdog", "Sleeper", "ParlayPlay", "Fliff", "Rebet", "Onyx"];

export function Builder({ boardProps, onSaved }: { boardProps: Prop[]; onSaved: () => void }) {
  const [picks, setPicks] = useState<Pick[]>([]);
  const [selected, setSelected] = useState<BuilderLeg[]>([]);
  const [platform, setPlatform] = useState<Platform>("Underdog");
  const [playType, setPlayType] = useState<PlayType>("Power");
  const [stake, setStake] = useState(20);
  const [haircut, setHaircut] = useState(0.9);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetch("/api/picks", { cache: "no-store" }).then((r) => r.json())
      .then((j) => setPicks(j.picks ?? [])).catch(() => setPicks([]));
  }, []);

  const focus = useMemo(() => boardProps.filter((p) => p.in_focus), [boardProps]);
  const legs = useMemo(() => buildLegs(focus, picks), [focus, picks]);
  const pickable = useMemo(
    () => legs.filter((l) => !selected.some((s) => s.player === l.player && s.prop_type === l.prop_type && s.line === l.line)),
    [legs, selected]);
  const unlogged = useMemo(() => legs.filter((l) => !l.hasLoggedPick), [legs]);

  const corr = useMemo(() => correlationGroups(selected), [selected]);
  const corrKeys = useMemo(() => new Set(corr.flat().map((l) => l.player + l.prop_type)), [corr]);
  const multiplier = useMemo(() => {
    if (selected.length === 0) return 0;
    try { return multiplierFor(platform, playType, selected.length, selected.map((l) => l.byPlatform[platform]?.multiplier ?? 1), selected[0]?.american ?? null); }
    catch { return 0; }
  }, [platform, playType, selected]);
  const winP = useMemo(() => allHitProb(selected, haircut), [selected, haircut]);
  const ev = multiplier > 0 ? slipEV(stake, multiplier, winP) : 0;
  const route = useMemo(() => routePlan(selected), [selected]);

  function add(l: BuilderLeg) { setSelected([...selected, l]); }
  function remove(i: number) { setSelected(selected.filter((_, idx) => idx !== i)); }

  async function save() {
    setSaving(true);
    try {
      const res = await fetch("/api/bets", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ platform, play_type: playType, stake,
          legs: selected.map((l) => ({ player: l.player, team: l.team, prop_type: l.prop_type, line: l.line,
            side: l.side, american: l.american, multiplier: l.byPlatform[platform]?.multiplier ?? 1, edge: l.byPlatform[platform]?.edge ?? null })) }) });
      if (res.ok) { setSelected([]); onSaved(); }
    } finally { setSaving(false); }
  }

  return (
    <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <select value={platform} onChange={(e) => setPlatform(e.target.value as Platform)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
            {PLATFORMS.map((p) => <option key={p}>{p}</option>)}
          </select>
          <select value={playType} onChange={(e) => setPlayType(e.target.value as PlayType)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
            <option>Power</option><option>Flex</option>
          </select>
          <label className="flex items-center gap-1"><span className="text-neutral-500">$</span>
            <input type="number" min={1} value={stake} onChange={(e) => setStake(Number(e.target.value))} className="w-20 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" /></label>
          <label className="flex items-center gap-1 text-neutral-500">corr
            <input type="number" step={0.05} min={0} max={1} value={haircut} onChange={(e) => setHaircut(Number(e.target.value))} className="w-16 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" /></label>
        </div>

        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Slip ({selected.length})</div>
        {selected.length === 0 && <div className="text-neutral-600">Add legs from your focus picks below.</div>}
        {selected.map((l, i) => (
          <div key={i} className="flex items-center justify-between border-b border-neutral-900 py-1">
            <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}
              <span className="ml-2 text-neutral-500">{l.confidence != null ? `${l.confidence}%` : "no pick"}</span>
              {corrKeys.has(l.player + l.prop_type) && <span className="ml-2 text-amber-400" title="same-game leg">corr</span>}
              <span className="ml-2 text-neutral-600">best: {l.bestPlatform}</span>
            </span>
            <button onClick={() => remove(i)} className="text-neutral-500 hover:text-red-400">×</button>
          </div>
        ))}

        <div className="mt-3 max-h-72 overflow-y-auto">
          <div className="mb-1 text-xs uppercase tracking-wide text-neutral-500">Focus picks</div>
          {pickable.map((l) => (
            <button key={l.player + l.prop_type + l.line} onClick={() => add(l)} className="flex w-full items-center justify-between border-b border-neutral-900 py-1 text-left hover:bg-neutral-900">
              <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}</span>
              <span className="text-neutral-500">{l.confidence != null ? `${l.confidence}%` : "—"} · {l.bestPlatform}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
        <div className="mb-3 grid grid-cols-2 gap-3">
          <Stat label="True win prob" value={fmtPct(selected.length ? winP : null)} />
          <Stat label="Multiplier" value={multiplier > 0 ? `${multiplier.toFixed(2)}×` : "—"} />
          <Stat label="Payout" value={fmtMoney(multiplier > 0 ? potentialPayout(stake, multiplier) : null)} />
          <Stat label="EV (info)" value={selected.length ? fmtSignedMoney(ev) : "—"} accent={ev >= 0 ? "pos" : "neg"} />
        </div>
        {corr.length > 0 && <div className="mb-3 rounded border border-amber-900/50 bg-amber-950/30 p-2 text-xs text-amber-300">
          {corr.length} same-game group{corr.length > 1 ? "s" : ""} — win prob haircut applied. Correlated legs share game risk.
        </div>}
        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Routing</div>
        {Object.entries(route.byBook).map(([book, ls]) => (
          <div key={book} className="border-b border-neutral-900 py-1">{book}: {ls.length} leg{ls.length > 1 ? "s" : ""} ({ls.map((l) => l.player.split(" ").slice(-1)).join(", ")})</div>
        ))}
        {route.singles.length > 0 && <div className="py-1 text-emerald-400">Better as singles: {route.singles.map((l) => `${l.player.split(" ").slice(-1)} (${l.bestPlatform})`).join(", ")}</div>}
        {unlogged.length > 0 && <div className="mt-3 text-xs text-neutral-600">{unlogged.length} focus prop{unlogged.length > 1 ? "s" : ""} with no logged pick — run through the skill.</div>}
        <button disabled={saving || selected.length === 0} onClick={save} className="mt-4 w-full rounded bg-emerald-700 px-3 py-2 font-medium text-white disabled:opacity-40">
          {saving ? "Saving…" : "Send to Ledger"}
        </button>
      </div>
    </div>
  );
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: "pos" | "neg" }) {
  const color = accent === "pos" ? "text-emerald-400" : accent === "neg" ? "text-red-400" : "text-neutral-200";
  return <div><div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div><div className={`text-lg font-medium ${color}`}>{value}</div></div>;
}
```

- [ ] **Step 2: Add the tab to `ViewToggle.tsx`**

Change the `View` type and add a tab button:

```ts
export type View = "focus" | "board" | "ledger" | "builder";
```

After the `ledger` tab line, add:
```tsx
      {tab("builder", "Builder")}
```

- [ ] **Step 3: Wire `DashboardShell.tsx`**

Add the import near the other component imports:
```tsx
import { Builder } from "./Builder";
```

Add a branch before the `view === "ledger"` block (reuse the existing `refreshSlips`):
```tsx
      {view === "builder" ? (
        <Builder boardProps={board.props} onSaved={() => { setView("ledger"); void refreshSlips(); }} />
      ) : view === "ledger" ? (
```

(Convert the existing `view === "ledger" ? (...) : (...)` into the chained `view === "builder" ? (...) : view === "ledger" ? (...) : (...)`.)

- [ ] **Step 4: Typecheck + full test suite**

Run: `cd dashboard && npx tsc --noEmit`
Expected: clean.

Run: `cd dashboard && npx vitest run`
Expected: PASS (all suites, including the new picksServer + slipBuilder tests).

- [ ] **Step 5: Commit**

```bash
git add dashboard/components/Builder.tsx dashboard/components/ViewToggle.tsx dashboard/components/DashboardShell.tsx
git commit -m "feat(builder): Builder tab — focus legs, correlation, routing, EV"
```

---

### Task 5: Verify + PR

- [ ] **Step 1: Full verification**

Run: `cd dashboard && npx tsc --noEmit && npx vitest run`
Expected: clean + all green.
Run (from repo root): `python -m pytest -q`
Expected: still green (no Python touched, sanity check).

- [ ] **Step 2: Push + open PR (do NOT merge — leave for the user)**

Push `feat/slip-builder`, open a PR to `main` titled `feat(builder): Build 3 slip builder` via the PowerShell `Invoke-RestMethod` flow (token from `git credential fill`; see prior PRs). Do NOT auto-merge — the user merges explicitly (revertable via `git revert -m 1`).

- [ ] **Step 3: (After merge, user-driven) deploy**

`cd dashboard && vercel deploy --prod --yes` — only on the user's explicit go-ahead. Requires no new env vars (reuses `AIRTABLE_API_KEY`/`AIRTABLE_BASE_ID`; `AIRTABLE_PICKS_TABLE_ID` defaults in code).

---

## Self-Review

**Spec coverage:**
- Purpose / evaluator shape → Tasks 2-4 (informational EV, user-assembled). ✓
- Data sources & join (board + Picks, graceful overlay) → Task 1 (`listTodaysPicks`, error→empty) + Task 2 (`buildLegs` fallback + `hasLoggedPick`). ✓
- `GET /api/picks` → Task 1. ✓
- `slipBuilder.ts` (overlay, bestBook, gameKey, correlationGroups, trueAllHitProb→`allHitProb`, slipEV, routePlan) → Tasks 2-3. ✓
- Builder tab + send-to-Ledger reuse `POST /api/bets` → Task 4. ✓
- Probability = Confidence with board fallback → Task 2 `buildLegs`. ✓
- Correlation flag + adjustable haircut → Task 2 `allHitProb` + Task 4 UI haircut control. ✓
- Cross-book routing + single-bet split → Task 3 + Task 4 UI. ✓
- "Focus props with no logged pick" list → Task 4 `unlogged`. ✓
- Graceful degradation → Task 1 route returns `{picks:[]}` on error; Task 2 fallback prob. ✓
- Out-of-scope (recommender, fitted correlation, calibration view, Kelly, live single-bet scraping) → not built. ✓

**Placeholder scan:** No TBD/TODO; every code step has complete code. Flex partial-tier EV is intentionally not in v1 — `slipEV` uses the all-hit (win) prob applied to the slip multiplier, a conservative simplification consistent with "EV informational." Documented here, not a silent gap.

**Type consistency:** `BuilderLeg` shape is identical across Tasks 2-4; `Pick` defined in Task 1 and consumed in Task 2; `allHitProb`/`slipEV`/`routePlan`/`buildLegs` signatures match between definition and the component. `multiplierFor`/`potentialPayout`/`fmtMoney`/`fmtSignedMoney`/`fmtPct` are existing exports. ✓
