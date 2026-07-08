# The Edge — Dashboard Redesign (Program §A) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Load the `agent-skills:frontend-ui-engineering` skill before the component tasks (5–6) — production-quality states and layout discipline apply.

**Goal:** Reorganize the dashboard around three feed workspaces (Reasoning / Market EV / Live) plus shared Ledger and Eval, with a left sidebar, URL-hash navigation, feed accent colors, a CLV-into-Eval fold, and an always-visible status bar whose robot-health dots derive from data freshness.

**Architecture:** Pure additions first (nav codec, health derivation — both fixture-tested), then a thin `/api/health` aggregator with a 60s in-memory cache, then the component restructure: `DashboardShell` swaps its `View` string for `{feed, sub}` synced to `window.location.hash`; `ViewToggle` is replaced by `Sidebar` (feeds) + `ReasoningTabs` (Focus/Board/Builder inside the Reasoning workspace). **Reorganization, not re-theming** — every existing component (PropTable, FeaturedProp, MatchupPanel, Builder, Ledger, ClvPanel, EvalPanel, MarketEv) moves house unmodified.

**Tech Stack:** TypeScript 5.5 / Next.js 14 App Router / React 18 / Tailwind (existing custom palette) / Vitest.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md` §A.
- Keep the established visual DNA: dark zinc (`bg`/`panel`/`line` tokens in tailwind.config.ts), mono numerals, density over decoration. Feed accents (identity ONLY — never for numbers): Reasoning `emerald-400`, Market EV `sky-400`, Live `amber-400`. Semantic number colors stay universal.
- No feed's numbers appear in another feed's workspace. Feeds meet only in Ledger (feed tags — already built) and Eval.
- Health dots derive from **data freshness, not the GitHub API**: scan = `board.json generated_at`; ev = `ev_board.json generated_at`; clv = newest `Closing Captured At`; grade = newest non-Pending pick's `Game Date`; settle = newest settled slip's `Date`. Zero-data states show gray "unknown", never red.
- Mobile: sidebar collapses to a fixed bottom icon bar (`lg:` breakpoint). No separate mobile design.
- Commands from repo root; `cd dashboard` then `npx vitest run` / `npx tsc --noEmit` / `npx next build`. Python suite must stay green (`python -m pytest tests/ -q`) — this plan shouldn't touch Python at all.
- Conventional commits, no `Co-Authored-By`. One PR: branch `feat/dashboard-redesign`. Deploy (final task) = `cd dashboard && npx vercel --prod --yes`, explicit per-session OK.

---

### Task 1: Nav model — `{feed, sub}` ↔ URL hash

**Files:**
- Create: `dashboard/lib/nav.ts`
- Test: `dashboard/__tests__/nav.test.ts`

**Interfaces:**
- Produces: `type Feed = "reasoning" | "market" | "live" | "ledger" | "eval"`; `type ReasoningSub = "focus" | "board" | "builder"`; `interface NavState { feed: Feed; sub: ReasoningSub }`; `DEFAULT_NAV`; `parseHash(hash: string): NavState` (junk → default; `sub` only meaningful for reasoning); `toHash(nav: NavState): string` (`#reasoning/board`, `#market`, …).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/dashboard-redesign
```

Create `dashboard/__tests__/nav.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { parseHash, toHash, DEFAULT_NAV } from "@/lib/nav";

describe("nav hash codec", () => {
  it("round-trips every state", () => {
    for (const nav of [
      { feed: "reasoning", sub: "focus" }, { feed: "reasoning", sub: "board" },
      { feed: "reasoning", sub: "builder" }, { feed: "market", sub: "focus" },
      { feed: "live", sub: "focus" }, { feed: "ledger", sub: "focus" }, { feed: "eval", sub: "focus" },
    ] as const) {
      expect(parseHash(toHash(nav))).toEqual(nav);
    }
  });
  it("hash strings are stable and linkable", () => {
    expect(toHash({ feed: "reasoning", sub: "board" })).toBe("#reasoning/board");
    expect(toHash({ feed: "market", sub: "focus" })).toBe("#market");
  });
  it("junk and empty hashes fall back to the default", () => {
    expect(parseHash("")).toEqual(DEFAULT_NAV);
    expect(parseHash("#nonsense/whatever")).toEqual(DEFAULT_NAV);
    expect(parseHash("#reasoning/junk")).toEqual({ feed: "reasoning", sub: "focus" });
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/nav.test.ts` — FAIL (module missing).

- [ ] **Step 3: Implement `dashboard/lib/nav.ts`**

```ts
// Feed-workspace navigation, synced to the URL hash so views are linkable and
// survive reloads. `sub` only applies inside the Reasoning workspace.
export type Feed = "reasoning" | "market" | "live" | "ledger" | "eval";
export type ReasoningSub = "focus" | "board" | "builder";
export interface NavState { feed: Feed; sub: ReasoningSub; }

const FEEDS: Feed[] = ["reasoning", "market", "live", "ledger", "eval"];
const SUBS: ReasoningSub[] = ["focus", "board", "builder"];

export const DEFAULT_NAV: NavState = { feed: "reasoning", sub: "focus" };

export function parseHash(hash: string): NavState {
  const [feedRaw, subRaw] = hash.replace(/^#/, "").split("/");
  const feed = FEEDS.includes(feedRaw as Feed) ? (feedRaw as Feed) : "reasoning";
  const sub = feed === "reasoning" && SUBS.includes(subRaw as ReasoningSub)
    ? (subRaw as ReasoningSub) : "focus";
  return { feed, sub };
}

export function toHash(nav: NavState): string {
  return nav.feed === "reasoning" ? `#reasoning/${nav.sub}` : `#${nav.feed}`;
}
```

- [ ] **Step 4: Run + commit**

Run: `cd dashboard` then `npx vitest run __tests__/nav.test.ts` — ALL PASS.

```bash
git add dashboard/lib/nav.ts dashboard/__tests__/nav.test.ts
git commit -m "feat(redesign): feed/sub nav model with URL-hash codec"
```

---

### Task 2: Health derivation (pure)

**Files:**
- Create: `dashboard/lib/health.ts`
- Test: `dashboard/__tests__/health.test.ts`

**Interfaces:**
- Produces: `type RobotStatus = "ok" | "late" | "stale" | "unknown"`; `interface HealthInputs { now: string; boardAt: string | null; evAt: string | null; clvAt: string | null; gradedAt: string | null; settledAt: string | null }`; `interface Health { scan: RobotStatus; ev: RobotStatus; clv: RobotStatus; grade: RobotStatus; settle: RobotStatus; boardAt: string | null }`; `deriveHealth(i: HealthInputs): Health`.
- Thresholds (hours), documented in code: scan/ev ok ≤ 2, late ≤ 14 (the overnight scan gap is ~12h — expected, not an alarm); clv/grade/settle ok ≤ 48, late ≤ 96 ("ran within the last two nights"; grade/settle anchor on game/slip *dates*, which lag the actual run by up to a day).

- [ ] **Step 1: Write the failing tests**

Create `dashboard/__tests__/health.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { deriveHealth } from "@/lib/health";

const NOW = "2026-07-08T22:00:00Z";
const base = { now: NOW, boardAt: null, evAt: null, clvAt: null, gradedAt: null, settledAt: null };

describe("deriveHealth", () => {
  it("fresh board is ok, overnight-gap board is late, day-old is stale", () => {
    expect(deriveHealth({ ...base, boardAt: "2026-07-08T21:30:00Z" }).scan).toBe("ok");
    expect(deriveHealth({ ...base, boardAt: "2026-07-08T10:00:00Z" }).scan).toBe("late");
    expect(deriveHealth({ ...base, boardAt: "2026-07-07T10:00:00Z" }).scan).toBe("stale");
  });
  it("nightly robots tolerate two nights before stale", () => {
    expect(deriveHealth({ ...base, clvAt: "2026-07-07T08:00:00Z" }).clv).toBe("ok");     // ~38h
    expect(deriveHealth({ ...base, clvAt: "2026-07-05T08:00:00Z" }).clv).toBe("late");   // ~86h
    expect(deriveHealth({ ...base, clvAt: "2026-07-01T08:00:00Z" }).clv).toBe("stale");
  });
  it("missing or unparseable data is unknown, never red", () => {
    const h = deriveHealth(base);
    expect(h.scan).toBe("unknown");
    expect(h.grade).toBe("unknown");
    expect(deriveHealth({ ...base, evAt: "not-a-date" }).ev).toBe("unknown");
  });
  it("date-only timestamps (grade/settle anchors) parse fine", () => {
    expect(deriveHealth({ ...base, gradedAt: "2026-07-08" }).grade).toBe("ok");
  });
});
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/health.test.ts` — FAIL (module missing).

- [ ] **Step 3: Implement `dashboard/lib/health.ts`**

```ts
// Robot health from DATA freshness, not the GitHub API: if the artifacts are fresh,
// the robots ran; if they're stale, something's wrong regardless of what CI says.
export type RobotStatus = "ok" | "late" | "stale" | "unknown";

export interface HealthInputs {
  now: string;
  boardAt: string | null;    // board.json generated_at
  evAt: string | null;       // ev_board.json generated_at
  clvAt: string | null;      // newest Closing Captured At
  gradedAt: string | null;   // newest non-Pending pick's Game Date
  settledAt: string | null;  // newest settled slip's Date
}

export interface Health {
  scan: RobotStatus; ev: RobotStatus;
  clv: RobotStatus; grade: RobotStatus; settle: RobotStatus;
  boardAt: string | null;
}

const HOUR = 3_600_000;

function status(at: string | null, now: string, okH: number, lateH: number): RobotStatus {
  if (!at) return "unknown";
  const age = new Date(now).getTime() - new Date(at).getTime();
  if (Number.isNaN(age)) return "unknown";
  if (age <= okH * HOUR) return "ok";
  if (age <= lateH * HOUR) return "late";
  return "stale";
}

export function deriveHealth(i: HealthInputs): Health {
  return {
    // Scan/ev run every 30-60 min in the window; the ~12h overnight gap is expected.
    scan: status(i.boardAt, i.now, 2, 14),
    ev: status(i.evAt, i.now, 2, 14),
    // Nightly robots anchor on dates that lag the run by up to a day — two nights
    // of slack before "stale" avoids false alarms on quiet slates.
    clv: status(i.clvAt, i.now, 48, 96),
    grade: status(i.gradedAt, i.now, 48, 96),
    settle: status(i.settledAt, i.now, 48, 96),
    boardAt: i.boardAt,
  };
}
```

- [ ] **Step 4: Run + commit**

Run: `cd dashboard` then `npx vitest run __tests__/health.test.ts` — ALL PASS.

```bash
git add dashboard/lib/health.ts dashboard/__tests__/health.test.ts
git commit -m "feat(redesign): pure robot-health derivation from artifact freshness"
```

---

### Task 3: Airtable freshness lookups + `/api/health`

**Files:**
- Modify: `dashboard/lib/airtableServer.ts` (add `healthTimestamps`)
- Create: `dashboard/app/api/health/route.ts`
- Test: `dashboard/__tests__/picksServer.test.ts` (append)

**Interfaces:**
- Produces: `healthTimestamps(o?) -> Promise<{ clvAt: string | null; gradedAt: string | null; settledAt: string | null }>` — three pageSize=1 sorted+filtered Airtable queries (cheap); `GET /api/health` → `{ health: Health }`, 60s in-memory cache, every input fail-soft to null.

- [ ] **Step 1: Failing test** (append to `dashboard/__tests__/picksServer.test.ts`; reuse its env pattern — note this helper needs BOTH table ids, so extend the env fixture: `const env2 = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "b", AIRTABLE_PICKS_TABLE_ID: "tp", AIRTABLE_BETS_TABLE_ID: "tb" };`)

```ts
  it("healthTimestamps issues three page-1 sorted queries and maps fields", async () => {
    const urls: string[] = [];
    const bodies = [
      { records: [{ fields: { "Closing Captured At": "2026-07-08T08:00:00Z" } }] },
      { records: [{ fields: { "Game Date": "2026-07-07" } }] },
      { records: [] },
    ];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => bodies.shift() } as Response;
    }) as unknown as typeof fetch;
    const t = await healthTimestamps({ fetchImpl, env: env2 });
    expect(t.clvAt).toBe("2026-07-08T08:00:00Z");
    expect(t.gradedAt).toBe("2026-07-07");
    expect(t.settledAt).toBeNull();
    expect(decodeURIComponent(urls[0])).toContain("NOT({Closing Captured At}='')");
    expect(decodeURIComponent(urls[1])).toContain("NOT({Result}='Pending')");
    expect(urls.every((u) => u.includes("pageSize=1"))).toBe(true);
  });
```

- [ ] **Step 2: Run to verify failure**

Run: `cd dashboard` then `npx vitest run __tests__/picksServer.test.ts` — FAIL (`healthTimestamps` not exported).

- [ ] **Step 3: Implement**

In `dashboard/lib/airtableServer.ts` (adapt the two config helpers to the file's actual names — `cfgPicks` for picks and the bets `cfg`/`baseUrl` pair; both exist):

```ts
async function newestField(
  url: string, apiKey: string, formula: string, sortField: string, field: string,
  fetchImpl: typeof fetch,
): Promise<string | null> {
  try {
    const full = `${url}?pageSize=1&filterByFormula=${encodeURIComponent(formula)}`
      + `&sort%5B0%5D%5Bfield%5D=${encodeURIComponent(sortField)}&sort%5B0%5D%5Bdirection%5D=desc`;
    const res = await fetchImpl(full, { headers: { Authorization: `Bearer ${apiKey}` } });
    if (!res.ok) return null;
    const data = await res.json() as { records?: { fields: Record<string, unknown> }[] };
    const v = data.records?.[0]?.fields?.[field];
    return v == null ? null : String(v);
  } catch {
    return null;
  }
}

/** Freshness anchors for the status bar's nightly-robot dots. Each is one
 * pageSize=1 query; every failure degrades to null ("unknown"), never throws. */
export async function healthTimestamps(
  o: { fetchImpl?: typeof fetch; env?: PicksEnv & { AIRTABLE_BETS_TABLE_ID?: string } } = {},
): Promise<{ clvAt: string | null; gradedAt: string | null; settledAt: string | null }> {
  const e = cfgPicks(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const picksUrl = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${e.AIRTABLE_PICKS_TABLE_ID}`;
  const betsTable = (o.env as Record<string, string> | undefined)?.AIRTABLE_BETS_TABLE_ID
    ?? process.env.AIRTABLE_BETS_TABLE_ID ?? "tblNWQpLulcDeT0d6";
  const betsUrl = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${betsTable}`;
  const [clvAt, gradedAt, settledAt] = await Promise.all([
    newestField(picksUrl, e.AIRTABLE_API_KEY, "NOT({Closing Captured At}='')", "Closing Captured At", "Closing Captured At", fetchImpl),
    newestField(picksUrl, e.AIRTABLE_API_KEY, "NOT({Result}='Pending')", "Game Date", "Game Date", fetchImpl),
    newestField(betsUrl, e.AIRTABLE_API_KEY, "NOT({Result}='Pending')", "Date", "Date", fetchImpl),
  ]);
  return { clvAt, gradedAt, settledAt };
}
```

Create `dashboard/app/api/health/route.ts`:

```ts
import { NextResponse } from "next/server";
import { deriveHealth } from "@/lib/health";
import { healthTimestamps } from "@/lib/airtableServer";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

let cache: { at: number; body: unknown } | null = null;

async function generatedAt(url: string | undefined): Promise<string | null> {
  if (!url) return null;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    const j = await res.json() as { generated_at?: string };
    return j.generated_at ?? null;
  } catch {
    return null;
  }
}

export async function GET() {
  if (cache && Date.now() - cache.at < 60_000) return NextResponse.json(cache.body);
  const [boardAt, evAt, stamps] = await Promise.all([
    generatedAt(process.env.BOARD_BLOB_URL),
    generatedAt(process.env.EV_BLOB_URL),
    healthTimestamps(),
  ]);
  const body = { health: deriveHealth({ now: new Date().toISOString(), boardAt, evAt, ...stamps }) };
  cache = { at: Date.now(), body };
  return NextResponse.json(body);
}
```

- [ ] **Step 4: Run + commit**

Run: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — ALL PASS.

```bash
git add dashboard/lib/airtableServer.ts dashboard/app/api/health/route.ts dashboard/__tests__/picksServer.test.ts
git commit -m "feat(redesign): /api/health — artifact-freshness robot dots, 60s cache"
```

---

### Task 4: StatusBar, Sidebar, ReasoningTabs, LiveOffline components

**Files:**
- Create: `dashboard/components/StatusBar.tsx`, `dashboard/components/Sidebar.tsx`, `dashboard/components/ReasoningTabs.tsx`, `dashboard/components/LiveOffline.tsx`

**Interfaces:**
- Consumes: `/api/health` (Task 3), `/api/bets` (existing), `Health`/`RobotStatus` (Task 2), `Feed`/`ReasoningSub` (Task 1), `etDateString` from `@/lib/dates`, `fmtSignedMoney` from `@/lib/format`, `Slip` from `@/lib/betTypes`.
- Produces: `<StatusBar />` (self-fetching); `<Sidebar feed onChange />`; `<ReasoningTabs sub onChange boardCount />`; `<LiveOffline />` (placeholder until the Live EV build replaces it).

- [ ] **Step 1: Implement `dashboard/components/StatusBar.tsx`**

```tsx
"use client";
import { useEffect, useState } from "react";
import type { Health, RobotStatus } from "@/lib/health";
import type { Slip } from "@/lib/betTypes";
import { etDateString } from "@/lib/dates";
import { fmtSignedMoney } from "@/lib/format";

const DOT: Record<RobotStatus, string> = {
  ok: "bg-emerald-400", late: "bg-amber-400", stale: "bg-red-400", unknown: "bg-zinc-600",
};

export function StatusBar() {
  const [health, setHealth] = useState<Health | null>(null);
  const [todayPl, setTodayPl] = useState<number | null>(null);
  const [bankroll, setBankroll] = useState<number | null>(null);

  useEffect(() => {
    const load = () => {
      fetch("/api/health", { cache: "no-store" }).then((r) => r.json())
        .then((j) => setHealth(j.health ?? null)).catch(() => {});
      fetch("/api/bets", { cache: "no-store" }).then((r) => r.json())
        .then((j) => {
          const today = etDateString();
          const slips: Slip[] = j.slips ?? [];
          setTodayPl(slips.filter((s) => s.date === today && s.result !== "Pending")
            .reduce((a, s) => a + s.actual_pl, 0));
        }).catch(() => {});
    };
    load();
    const v = Number(localStorage.getItem("edge.bankroll"));
    if (Number.isFinite(v) && v > 0) setBankroll(v);
    const t = setInterval(load, 5 * 60_000);
    return () => clearInterval(t);
  }, []);

  const scanned = health?.boardAt
    ? new Date(health.boardAt).toLocaleString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET"
    : "—";
  const dots: [string, RobotStatus][] = health
    ? [["scan", health.scan], ["ev", health.ev], ["grade", health.grade], ["clv", health.clv], ["settle", health.settle]]
    : [];

  return (
    <div className="flex items-center justify-between border-b border-line bg-panel px-4 py-1.5 text-xs">
      <div className="flex items-center gap-3">
        <span className="font-medium text-zinc-100">The Edge</span>
        <span className="text-faint">scanned {scanned}</span>
      </div>
      <div className="flex items-center gap-3">
        {dots.map(([name, s]) => (
          <span key={name} className="flex items-center gap-1 text-faint" title={`${name}: ${s}`}>
            <span className={`inline-block h-1.5 w-1.5 rounded-full ${DOT[s]}`} />{name}
          </span>
        ))}
      </div>
      <div className="flex items-center gap-3 font-mono">
        {bankroll != null && <span className="text-muted">bank ${bankroll.toFixed(0)}</span>}
        {todayPl != null && <span className={todayPl > 0 ? "text-emerald-400" : todayPl < 0 ? "text-red-400" : "text-faint"}>today {fmtSignedMoney(todayPl)}</span>}
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Implement `dashboard/components/Sidebar.tsx`**

```tsx
"use client";
import type { Feed } from "@/lib/nav";

const ITEMS: { feed: Feed; label: string; accent: string; short: string }[] = [
  { feed: "reasoning", label: "Reasoning", accent: "border-emerald-400 text-emerald-400", short: "RSN" },
  { feed: "market", label: "Market EV", accent: "border-sky-400 text-sky-400", short: "MKT" },
  { feed: "live", label: "Live", accent: "border-amber-400 text-amber-400", short: "LIVE" },
];
const SHARED: { feed: Feed; label: string; short: string }[] = [
  { feed: "ledger", label: "Ledger", short: "LGR" },
  { feed: "eval", label: "Eval", short: "EVAL" },
];

export function Sidebar({ feed, onChange }: { feed: Feed; onChange: (f: Feed) => void }) {
  const item = (f: Feed, label: string, accent?: string) => (
    <button key={f} onClick={() => onChange(f)}
      className={`w-full border-l-2 px-3 py-2 text-left text-sm ${
        feed === f
          ? `${accent ?? "border-zinc-100 text-zinc-100"} bg-panel font-medium`
          : "border-transparent text-faint hover:text-zinc-300"
      }`}>
      {label}
    </button>
  );
  return (
    <>
      {/* desktop: left rail */}
      <nav className="hidden w-40 shrink-0 border-r border-line pt-4 lg:block">
        <div className="mb-1 px-3 text-[10px] uppercase tracking-wider text-faint">Feeds</div>
        {ITEMS.map((i) => item(i.feed, i.label, i.accent))}
        <div className="my-3 border-t border-line" />
        {SHARED.map((i) => item(i.feed, i.label))}
      </nav>
      {/* mobile: bottom icon bar */}
      <nav className="fixed inset-x-0 bottom-0 z-10 flex justify-around border-t border-line bg-panel py-2 lg:hidden">
        {[...ITEMS, ...SHARED.map((s) => ({ ...s, accent: "" }))].map((i) => (
          <button key={i.feed} onClick={() => onChange(i.feed)}
            className={`px-2 text-[11px] ${feed === i.feed ? "font-medium text-zinc-100" : "text-faint"}`}>
            {i.short}
          </button>
        ))}
      </nav>
    </>
  );
}
```

- [ ] **Step 3: Implement `dashboard/components/ReasoningTabs.tsx`** (the old ViewToggle, scoped to the Reasoning workspace)

```tsx
"use client";
import type { ReasoningSub } from "@/lib/nav";

export function ReasoningTabs({ sub, onChange, boardCount }:
  { sub: ReasoningSub; onChange: (s: ReasoningSub) => void; boardCount: number }) {
  const tab = (s: ReasoningSub, label: string) => (
    <button key={s} onClick={() => onChange(s)}
      className={`pb-2 text-sm ${sub === s ? "border-b-2 border-zinc-100 font-medium text-zinc-100" : "text-faint"}`}>
      {label}
    </button>
  );
  return (
    <div className="flex gap-5 border-b border-line">
      {tab("focus", "Focus")}
      {tab("board", `Board · ${boardCount.toLocaleString()}`)}
      {tab("builder", "Builder")}
    </div>
  );
}
```

- [ ] **Step 4: Implement `dashboard/components/LiveOffline.tsx`**

```tsx
export function LiveOffline() {
  return (
    <div className="mt-4 rounded-lg border border-line bg-panel p-8 text-sm text-faint">
      <div className="mb-1 font-medium text-zinc-200">Live engine offline</div>
      <p>Live EV runs on your machine on game nights: <code className="text-amber-400">python -m edge.live_run_cli</code>,
        then open this dashboard locally (<code>npm run dev</code>). The deployed site always shows this state.</p>
    </div>
  );
}
```

- [ ] **Step 5: Type check + commit**

Run: `cd dashboard` then `npx tsc --noEmit` — clean (components are not yet referenced; that's fine).

```bash
git add dashboard/components/StatusBar.tsx dashboard/components/Sidebar.tsx dashboard/components/ReasoningTabs.tsx dashboard/components/LiveOffline.tsx
git commit -m "feat(redesign): StatusBar, Sidebar, ReasoningTabs, LiveOffline components"
```

---

### Task 5: Restructure `DashboardShell` around feed workspaces

**Files:**
- Modify: `dashboard/components/DashboardShell.tsx` (full rewrite below)
- Modify: `dashboard/app/layout.tsx` (only if body padding fights the bottom bar — add `pb-12 lg:pb-0` to the body class if scrolling clips behind the mobile nav)
- Delete: `dashboard/components/ViewToggle.tsx`

**Interfaces:**
- Consumes: everything from Tasks 1 + 4; all existing workspace components unchanged.
- Produces: hash-synced navigation; Eval workspace = `EvalPanel` + folded `ClvPanel` beneath a section rule; `boardCount` still shown on the Board tab.

- [ ] **Step 1: Rewrite `dashboard/components/DashboardShell.tsx`**

```tsx
"use client";
import { useEffect, useMemo, useState } from "react";
import type { Board } from "@/lib/types";
import type { Slip } from "@/lib/betTypes";
import { EMPTY_FILTERS, filterProps, sortProps, type FilterState, type SortKey } from "@/lib/filters";
import { DEFAULT_NAV, parseHash, toHash, type NavState } from "@/lib/nav";
import { Header } from "./Header";
import { MetricStrip } from "./MetricStrip";
import { StatusBar } from "./StatusBar";
import { Sidebar } from "./Sidebar";
import { ReasoningTabs } from "./ReasoningTabs";
import { Filters } from "./Filters";
import { PropTable } from "./PropTable";
import { FeaturedProp } from "./FeaturedProp";
import { MatchupPanel } from "./MatchupPanel";
import { BetForm } from "./BetForm";
import { Ledger } from "./Ledger";
import { Builder } from "./Builder";
import { ClvPanel } from "./ClvPanel";
import { EvalPanel } from "./EvalPanel";
import { MarketEv } from "./MarketEv";
import { LiveOffline } from "./LiveOffline";

export function DashboardShell({ board, live }: { board: Board; live: boolean }) {
  const [nav, setNav] = useState<NavState>(DEFAULT_NAV);
  useEffect(() => {
    setNav(parseHash(window.location.hash));
    const onHash = () => setNav(parseHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const go = (next: NavState) => { window.location.hash = toHash(next); setNav(next); };

  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const focusProps = useMemo(() => board.props.filter((p) => p.in_focus), [board]);
  const sortKey: SortKey = nav.sub === "focus" ? "rank" : "prob_over";
  const rows = useMemo(() => {
    const base = nav.sub === "focus" ? focusProps : filterProps(board.props, filters);
    return sortProps(base, sortKey);
  }, [nav.sub, focusProps, board, filters, sortKey]);
  const selected = useMemo(
    () => board.props.find((p) => p.id === selectedId) ?? rows[0] ?? null,
    [board, selectedId, rows]
  );

  const [slips, setSlips] = useState<Slip[]>([]);
  const refreshSlips = async () => {
    try {
      const res = await fetch("/api/bets", { cache: "no-store" });
      if (res.ok) setSlips((await res.json()).slips ?? []);
    } catch { /* ledger shows empty */ }
  };
  useEffect(() => { if (nav.feed === "ledger") void refreshSlips(); }, [nav.feed]);

  return (
    <>
      <StatusBar />
      <div className="mx-auto flex max-w-7xl">
        <Sidebar feed={nav.feed} onChange={(feed) => go({ feed, sub: nav.sub })} />
        <main className="min-w-0 flex-1 px-4 py-4 pb-16 lg:pb-6">
          {nav.feed === "reasoning" && (
            <>
              <Header board={board} exportProps={focusProps} live={live} />
              <div className="mb-4"><MetricStrip board={board} /></div>
              <ReasoningTabs sub={nav.sub} onChange={(sub) => go({ feed: "reasoning", sub })} boardCount={board.props.length} />
              {nav.sub === "board" && <Filters all={board.props} value={filters} onChange={setFilters} />}
              {nav.sub === "builder" ? (
                <Builder boardProps={board.props} onSaved={() => { go({ feed: "ledger", sub: "focus" }); void refreshSlips(); }} />
              ) : (
                <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)_300px]">
                  <div className="lg:max-h-[74vh] lg:overflow-y-auto">
                    <PropTable props={rows} selectedId={selected?.id ?? null} onSelect={setSelectedId} />
                  </div>
                  <FeaturedProp prop={selected} />
                  <MatchupPanel prop={selected} />
                </div>
              )}
            </>
          )}
          {nav.feed === "market" && <MarketEv />}
          {nav.feed === "live" && <LiveOffline />}
          {nav.feed === "ledger" && (
            <div className="mt-2 grid grid-cols-1 gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
              <BetForm boardProps={board.props} onSaved={refreshSlips} />
              <Ledger slips={slips} onChanged={refreshSlips} />
            </div>
          )}
          {nav.feed === "eval" && (
            <>
              <EvalPanel />
              <div className="mt-6 border-t border-line pt-2">
                <div className="mt-2 text-[10px] uppercase tracking-wider text-faint">Closing-line value</div>
                <ClvPanel />
              </div>
            </>
          )}
        </main>
      </div>
    </>
  );
}
```

- [ ] **Step 2: Delete the old toggle**

```bash
git rm dashboard/components/ViewToggle.tsx
```

(Nothing else imports it — `grep -rn "ViewToggle" dashboard/` must return nothing; if MarketEv or others import the `View` type, they don't — verify with the grep.)

- [ ] **Step 3: Full check**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

- [ ] **Step 4: Manual layout verification** (`npx next dev`, open http://localhost:3000)

- Sidebar shows the three accent-coded feeds + Ledger/Eval; hash updates per click (`#market`, `#reasoning/board`, …); reload lands on the same view.
- StatusBar shows dots (mostly gray/green depending on data) + scanned time.
- Reasoning workspace identical to the old Focus/Board/Builder experience.
- Eval shows EvalPanel with CLV folded beneath.
- Narrow the window below `lg`: sidebar disappears, bottom icon bar appears, nothing clips behind it.
Stop the dev server.

- [ ] **Step 5: Commit + PR**

```bash
git add dashboard/components/DashboardShell.tsx dashboard/app/layout.tsx
git commit -m "feat(redesign): feed-workspace shell — sidebar, hash nav, status bar, CLV folded into Eval"
git push -u origin feat/dashboard-redesign
gh pr create --title "feat: dashboard redesign — three feed workspaces + status bar" --body "Program §A per docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md: sidebar feeds (reasoning/market/live) + shared Ledger/Eval, URL-hash nav, artifact-freshness health dots, feed accents, CLV folded into Eval, mobile bottom bar. Reorganization only — no component internals changed."
```

After review: `gh pr merge --merge`.

---

### Task 6: Deploy + smoke (manual gate)

- [ ] **Step 1:** `git checkout main && git pull`, full suites green (`python -m pytest tests/ -q`; `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build`).
- [ ] **Step 2: MANUAL — deploy with explicit OK:** `cd dashboard && npx vercel --prod --yes`.
- [ ] **Step 3: Smoke (browser, authed):** sidebar nav works and hash-links are shareable; status bar dots reflect reality (scan/ev green during the window); Market EV workspace intact; Live shows the offline state; Eval shows the CLV fold; phone-width shows the bottom bar.

---

## Out of scope

Live workspace content (Live EV plan replaces `LiveOffline`). Per-feed Eval panels (needs settled per-feed data). Re-theming, animation, or component-internal redesigns. Today-P/L in the status bar counts settled slips only (pending slips aren't P/L yet).
