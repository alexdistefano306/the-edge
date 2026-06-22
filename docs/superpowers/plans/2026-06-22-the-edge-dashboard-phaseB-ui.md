# The Edge Dashboard — Phase B: Next.js Dashboard UI (Implementation Plan)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A dark, professional analyst-terminal dashboard (Next.js on Vercel) that reads `board.json`, shows the full board + ranked focus with a diverging confidence meter, a per-prop drill-down (inputs, recent-form-vs-line chart, splits), and a one-click blind export to the v3.0 skill.

**Architecture:** A Next.js App-Router app under `dashboard/`. A server component (`app/page.tsx`) calls `loadBoard()` — which fetches the published `board.json` from Blob in prod (env `BOARD_BLOB_URL`) and falls back to the committed `sample_board.json` fixture in dev — then renders a client `DashboardShell` that owns view/filter/selection state. All data math (filtering, sorting, formatting, blind export) lives in pure, unit-tested `lib/` functions; components are thin. Charts are hand-rolled SVG (no chart-lib dependency) for full control of the toned-down aesthetic.

**Tech Stack:** Next.js 14 (App Router) + TypeScript + Tailwind CSS; Vitest + Testing Library for the pure logic. No chart library. Reads the Phase A contract (`tests/fixtures/sample_board.json`).

**Aesthetic guardrail:** grounded professional terminal — dark charcoal layers, hairline borders, muted text, monospaced numerals, ONE calm accent per direction (emerald = OVER, amber = UNDER). No neon/glow, no gradients, and no sparse minimalism. (See spec §6.1 and the `edge-dashboard-design-taste` memory.)

---

## File Structure

```
dashboard/
  package.json, next.config.mjs, tsconfig.json, postcss.config.mjs,
  tailwind.config.ts, vitest.config.ts, .gitignore
  app/
    layout.tsx            # root layout, fonts, dark <body>
    globals.css           # Tailwind + theme tokens
    page.tsx              # server: loadBoard() -> <DashboardShell>
  lib/
    types.ts              # Board/Prop/Projection types (match the contract)
    board.ts              # loadBoard() — Blob URL or fixture
    format.ts             # leanColor, fmtProb, fmtPct, skipReasonLabel
    filters.ts            # FilterState, filterProps, sortProps
    exportList.ts         # buildExport (BLIND by default)
  components/
    DashboardShell.tsx    # client: holds view/filter/selection state
    Header.tsx            # wordmark, scan status, Refresh + Export
    SummaryBar.tsx        # source counts
    ViewToggle.tsx        # Focus / Board
    Filters.tsx           # book/type/team/search/rated-only
    PropTable.tsx         # rows
    PropRow.tsx           # one row + ConfidenceMeter
    ConfidenceMeter.tsx   # diverging SVG meter
    DrillDown.tsx         # selected-prop detail panel
    RecentFormChart.tsx   # last-15 vs line (SVG)
    ExportButton.tsx      # blind export -> clipboard + download
  fixtures/
    sample_board.json     # copy of tests/fixtures/sample_board.json
  __tests__/
    format.test.ts, filters.test.ts, exportList.test.ts, board.test.ts
```

Vercel project root = `dashboard/`. The Python `edge/` package is untouched.

---

### Task 1: Scaffold the Next.js app + theme + boot

**Files:** create the config files under `dashboard/`.

- [ ] **Step 1: Create `dashboard/package.json`**

```json
{
  "name": "the-edge-dashboard",
  "version": "0.1.0",
  "private": true,
  "scripts": {
    "dev": "next dev",
    "build": "next build",
    "start": "next start",
    "lint": "next lint",
    "test": "vitest run"
  },
  "dependencies": {
    "next": "14.2.5",
    "react": "18.3.1",
    "react-dom": "18.3.1"
  },
  "devDependencies": {
    "@types/node": "20.14.10",
    "@types/react": "18.3.3",
    "@types/react-dom": "18.3.0",
    "autoprefixer": "10.4.19",
    "postcss": "8.4.39",
    "tailwindcss": "3.4.6",
    "typescript": "5.5.3",
    "vitest": "2.0.3"
  }
}
```

- [ ] **Step 2: Create the config files**

`dashboard/next.config.mjs`:
```js
/** @type {import('next').NextConfig} */
const nextConfig = {};
export default nextConfig;
```

`dashboard/tsconfig.json`:
```json
{
  "compilerOptions": {
    "target": "ES2020",
    "lib": ["dom", "dom.iterable", "ES2020"],
    "allowJs": false,
    "skipLibCheck": true,
    "strict": true,
    "noEmit": true,
    "esModuleInterop": true,
    "module": "esnext",
    "moduleResolution": "bundler",
    "resolveJsonModule": true,
    "isolatedModules": true,
    "jsx": "preserve",
    "incremental": true,
    "plugins": [{ "name": "next" }],
    "paths": { "@/*": ["./*"] }
  },
  "include": ["next-env.d.ts", "**/*.ts", "**/*.tsx", ".next/types/**/*.ts"],
  "exclude": ["node_modules"]
}
```

`dashboard/postcss.config.mjs`:
```js
export default { plugins: { tailwindcss: {}, autoprefixer: {} } };
```

`dashboard/tailwind.config.ts`:
```ts
import type { Config } from "tailwindcss";
const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: "#0e0f12",        // page
        panel: "#16181d",     // cards/rows
        line: "#262a31",      // hairline borders
        muted: "#8b909a",     // secondary text
        faint: "#5c616b",     // tertiary text
        over: "#34d399",      // emerald-400, OVER
        under: "#fbbf24",     // amber-400, UNDER
      },
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
};
export default config;
```

`dashboard/.gitignore`:
```
node_modules
.next
.env*.local
next-env.d.ts
```

- [ ] **Step 3: Create `dashboard/app/globals.css`**

```css
@tailwind base;
@tailwind components;
@tailwind utilities;

html, body { background: #0e0f12; color: #e5e7eb; }
body { font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }
```

- [ ] **Step 4: Create `dashboard/app/layout.tsx`**

```tsx
import "./globals.css";
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "The Edge — MLB prop board",
  description: "Reasoning-first MLB prop dashboard",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-bg text-zinc-200">{children}</body>
    </html>
  );
}
```

- [ ] **Step 5: Create a placeholder `dashboard/app/page.tsx` (replaced in Task 11)**

```tsx
export default function Page() {
  return <main className="p-8 text-zinc-300">The Edge — scaffold OK</main>;
}
```

- [ ] **Step 6: Install and boot (your machine)**

Run: `cd dashboard && npm install && npm run dev`
Expected: dev server on `http://localhost:3000` shows "The Edge — scaffold OK" on a dark background. Stop with Ctrl-C.

- [ ] **Step 7: Commit**

```bash
git add dashboard/package.json dashboard/next.config.mjs dashboard/tsconfig.json \
  dashboard/postcss.config.mjs dashboard/tailwind.config.ts dashboard/.gitignore \
  dashboard/app/globals.css dashboard/app/layout.tsx dashboard/app/page.tsx
git commit -m "feat(dashboard): scaffold Next.js app with terminal theme"
```

---

### Task 2: Types + fixture + `loadBoard()`

**Files:**
- Create: `dashboard/lib/types.ts`, `dashboard/lib/board.ts`, `dashboard/fixtures/sample_board.json`, `dashboard/vitest.config.ts`, `dashboard/__tests__/board.test.ts`

- [ ] **Step 1: Copy the contract fixture into the app**

Run: `cp tests/fixtures/sample_board.json dashboard/fixtures/sample_board.json`
Expected: the file exists under `dashboard/fixtures/`.

- [ ] **Step 2: Create `dashboard/lib/types.ts`**

```ts
export type Lean = "OVER" | "UNDER" | "lean";

export interface Projection {
  mu: number;
  prob_over: number;
  variance_class: string;
  lean: Lean;
}

export interface FormGame { date: string | null; opp: string; value: number; over: boolean; }

export interface RecentForm {
  stat_key: string;
  games: FormGame[];
  sample: number;
  over_count: number;
  over_rate_vs_current_line: number | null;
  l5_avg: number;
  l15_avg: number;
}

export interface SplitSide { games: number; avg: number; }
export interface Splits { home: SplitSide; away: SplitSide; }

export interface Prop {
  id: string;
  player: string;
  player_id: number | null;
  team: string | null;
  opponent: string | null;
  venue: string | null;
  prop_type: string;
  line: number;
  book: string | null;
  projectable: boolean;
  in_focus: boolean;
  rank: number | null;
  prerank_score: number | null;
  projection: Projection | null;
  inputs: Record<string, unknown> | null;
  recent_form: RecentForm | null;
  splits: Splits | null;
  opponent_context: unknown | null;
  conditions: unknown | null;
  line_history: unknown[];
  data_gaps: string[];
  skip_reason: string | null;
}

export interface Board {
  schema_version: number;
  generated_at: string;
  season: number;
  slate: Record<string, unknown>;
  source_counts: Record<string, number>;
  props: Prop[];
}
```

- [ ] **Step 3: Create `dashboard/lib/board.ts`**

```ts
import type { Board } from "./types";
import sample from "@/fixtures/sample_board.json";

/** Load the board: from Vercel Blob in prod (BOARD_BLOB_URL), else the committed fixture. */
export async function loadBoard(): Promise<Board> {
  const url = process.env.BOARD_BLOB_URL;
  if (url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`board fetch failed: ${res.status}`);
    return (await res.json()) as Board;
  }
  return sample as unknown as Board;
}
```

- [ ] **Step 4: Create `dashboard/vitest.config.ts`**

```ts
import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL("./", import.meta.url)) } },
  test: { environment: "node", include: ["__tests__/**/*.test.ts"] },
});
```

- [ ] **Step 5: Write the failing test `dashboard/__tests__/board.test.ts`**

```ts
import { describe, it, expect } from "vitest";
import { loadBoard } from "@/lib/board";

describe("loadBoard", () => {
  it("falls back to the fixture when BOARD_BLOB_URL is unset", async () => {
    delete process.env.BOARD_BLOB_URL;
    const board = await loadBoard();
    expect(board.schema_version).toBe(2);
    expect(board.props.length).toBe(3);
    expect(board.props[0].projection?.lean).toBe("OVER");
  });
});
```

- [ ] **Step 6: Run the test**

Run: `cd dashboard && npx vitest run __tests__/board.test.ts`
Expected: PASS (1 test). (If it errors on JSON import, confirm `resolveJsonModule` is set — Task 1 Step 2.)

- [ ] **Step 7: Commit**

```bash
git add dashboard/lib/types.ts dashboard/lib/board.ts dashboard/fixtures/sample_board.json \
  dashboard/vitest.config.ts dashboard/__tests__/board.test.ts
git commit -m "feat(dashboard): board types + loadBoard with fixture fallback"
```

---

### Task 3: `format.ts` helpers (TDD)

**Files:** Create `dashboard/lib/format.ts`, `dashboard/__tests__/format.test.ts`

- [ ] **Step 1: Write the failing test `dashboard/__tests__/format.test.ts`**

```ts
import { describe, it, expect } from "vitest";
import { leanColor, fmtProb, fmtPct, skipReasonLabel } from "@/lib/format";

describe("format", () => {
  it("leanColor maps direction to one calm accent", () => {
    expect(leanColor("OVER")).toContain("over");
    expect(leanColor("UNDER")).toContain("under");
    expect(leanColor("lean")).toContain("faint");
  });
  it("fmtProb renders a leading-dot 2dp prob, dash for null", () => {
    expect(fmtProb(0.88)).toBe(".88");
    expect(fmtProb(0.5)).toBe(".50");
    expect(fmtProb(null)).toBe("—");
  });
  it("fmtPct renders a rounded percent, dash for null", () => {
    expect(fmtPct(0.667)).toBe("67%");
    expect(fmtPct(null)).toBe("—");
  });
  it("skipReasonLabel humanizes known codes and passes through unknown", () => {
    expect(skipReasonLabel("player_id_unresolved")).toBe("No MLB StatsAPI match");
    expect(skipReasonLabel(null)).toBe("");
    expect(skipReasonLabel("weird")).toBe("weird");
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/format.test.ts`
Expected: FAIL — cannot resolve `@/lib/format`.

- [ ] **Step 3: Implement `dashboard/lib/format.ts`**

```ts
import type { Lean } from "./types";

export function leanColor(lean: Lean): string {
  if (lean === "OVER") return "text-over";
  if (lean === "UNDER") return "text-under";
  return "text-faint";
}

export function fmtProb(p: number | null | undefined): string {
  if (p == null) return "—";
  return p.toFixed(2).replace(/^0(?=\.)/, "");
}

export function fmtPct(p: number | null | undefined, digits = 0): string {
  if (p == null) return "—";
  return `${(p * 100).toFixed(digits)}%`;
}

const SKIP: Record<string, string> = {
  player_id_unresolved: "No MLB StatsAPI match",
  no_projector: "No model for this prop yet",
  insufficient_history: "Not enough game history",
  not_projectable: "Not modeled — grading only",
};

export function skipReasonLabel(code: string | null): string {
  if (!code) return "";
  return SKIP[code] ?? code;
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/format.test.ts`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/format.ts dashboard/__tests__/format.test.ts
git commit -m "feat(dashboard): format helpers (lean color, prob, pct, skip labels)"
```

---

### Task 4: `filters.ts` — filter + sort (TDD)

**Files:** Create `dashboard/lib/filters.ts`, `dashboard/__tests__/filters.test.ts`

- [ ] **Step 1: Write the failing test `dashboard/__tests__/filters.test.ts`**

```ts
import { describe, it, expect } from "vitest";
import { filterProps, sortProps, EMPTY_FILTERS } from "@/lib/filters";
import type { Prop } from "@/lib/types";

const P = (over: number | null, extra: Partial<Prop>): Prop => ({
  id: extra.id ?? "x", player: extra.player ?? "P", player_id: 1, team: extra.team ?? "NYY",
  opponent: "BOS", venue: null, prop_type: extra.prop_type ?? "Hits", line: 1.5, book: extra.book ?? "UD",
  projectable: over != null, in_focus: false, rank: extra.rank ?? null, prerank_score: null,
  projection: over == null ? null : { mu: 1, prob_over: over, variance_class: "stable", lean: "OVER" },
  inputs: null, recent_form: null, splits: null, opponent_context: null, conditions: null,
  line_history: [], data_gaps: [], skip_reason: over == null ? "no_projector" : null,
});

const PROPS: Prop[] = [
  P(0.80, { id: "a", player: "Alpha", book: "UD", prop_type: "Strikeouts", rank: 1 }),
  P(0.60, { id: "b", player: "Bravo", book: "PP", prop_type: "Hits", rank: 2 }),
  P(null, { id: "c", player: "Charlie", book: "PP", prop_type: "Home Runs" }),
];

describe("filterProps", () => {
  it("filters by book, prop type, query, and rated-only", () => {
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, book: "PP" }).map(p => p.id)).toEqual(["b", "c"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, propType: "Hits" }).map(p => p.id)).toEqual(["b"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, query: "alp" }).map(p => p.id)).toEqual(["a"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, ratedOnly: true }).map(p => p.id)).toEqual(["a", "b"]);
  });
});

describe("sortProps", () => {
  it("sorts by rank, then by prob_over desc with unrated last", () => {
    expect(sortProps(PROPS, "rank").map(p => p.id)).toEqual(["a", "b", "c"]);
    expect(sortProps(PROPS, "prob_over").map(p => p.id)).toEqual(["a", "b", "c"]);
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/filters.test.ts`
Expected: FAIL — cannot resolve `@/lib/filters`.

- [ ] **Step 3: Implement `dashboard/lib/filters.ts`**

```ts
import type { Prop } from "./types";

export interface FilterState {
  book: string | null;
  propType: string | null;
  team: string | null;
  query: string;
  ratedOnly: boolean;
}

export const EMPTY_FILTERS: FilterState = {
  book: null, propType: null, team: null, query: "", ratedOnly: false,
};

export function filterProps(props: Prop[], f: FilterState): Prop[] {
  const q = f.query.trim().toLowerCase();
  return props.filter((p) => {
    if (f.book && p.book !== f.book) return false;
    if (f.propType && p.prop_type !== f.propType) return false;
    if (f.team && p.team !== f.team) return false;
    if (f.ratedOnly && !p.projectable) return false;
    if (q && !p.player.toLowerCase().includes(q)) return false;
    return true;
  });
}

export type SortKey = "rank" | "prob_over";

export function sortProps(props: Prop[], key: SortKey): Prop[] {
  const arr = [...props];
  if (key === "prob_over") {
    arr.sort((a, b) => (b.projection?.prob_over ?? -1) - (a.projection?.prob_over ?? -1));
  } else {
    arr.sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity));
  }
  return arr;
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/filters.test.ts`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/filters.ts dashboard/__tests__/filters.test.ts
git commit -m "feat(dashboard): filter + sort logic"
```

---

### Task 5: `exportList.ts` — BLIND export (TDD)

**Files:** Create `dashboard/lib/exportList.ts`, `dashboard/__tests__/exportList.test.ts`

- [ ] **Step 1: Write the failing test `dashboard/__tests__/exportList.test.ts`**

```ts
import { describe, it, expect } from "vitest";
import { buildExport } from "@/lib/exportList";
import type { Prop } from "@/lib/types";

const rated: Prop = {
  id: "a", player: "Alpha", player_id: 1, team: "NYY", opponent: "BOS", venue: "x",
  prop_type: "Hits", line: 1.5, book: "UD", projectable: true, in_focus: true, rank: 1, prerank_score: 0.3,
  projection: { mu: 1.8, prob_over: 0.82, variance_class: "stable", lean: "OVER" },
  inputs: { model: "hitter_per_pa" }, recent_form: null, splits: null,
  opponent_context: null, conditions: null, line_history: [], data_gaps: [], skip_reason: null,
};
const unrated: Prop = { ...rated, id: "b", projectable: false, projection: null, skip_reason: "no_projector" };

describe("buildExport", () => {
  it("includes only rated props and WITHHOLDS the line by default", () => {
    const out = buildExport([rated, unrated]);
    expect(out.length).toBe(1);
    expect(out[0].player).toBe("Alpha");
    expect("line" in out[0]).toBe(false);   // blind — the methodology guardrail
    expect(out[0].projection.lean).toBe("OVER");
  });
  it("includes the line only when explicitly opted in", () => {
    const out = buildExport([rated], true);
    expect(out[0].line).toBe(1.5);
  });
});
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd dashboard && npx vitest run __tests__/exportList.test.ts`
Expected: FAIL — cannot resolve `@/lib/exportList`.

- [ ] **Step 3: Implement `dashboard/lib/exportList.ts`**

```ts
import type { Prop } from "./types";

/** Build the reasoning list for the v3.0 skill. Lines are WITHHELD by default so
 *  the skill reasons blind (Step-0 methodology). includeLines is an explicit opt-in. */
export function buildExport(props: Prop[], includeLines = false): Record<string, unknown>[] {
  return props
    .filter((p) => p.projectable)
    .map((p) => {
      const item: Record<string, unknown> = {
        player: p.player,
        team: p.team,
        opponent: p.opponent,
        prop_type: p.prop_type,
        projection: p.projection,
        recent_form: p.recent_form,
        splits: p.splits,
        inputs: p.inputs,
        data_gaps: p.data_gaps,
      };
      if (includeLines) item.line = p.line;
      return item;
    });
}
```

- [ ] **Step 4: Run to verify it passes**

Run: `cd dashboard && npx vitest run __tests__/exportList.test.ts`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add dashboard/lib/exportList.ts dashboard/__tests__/exportList.test.ts
git commit -m "feat(dashboard): blind export builder (lines withheld by default)"
```

---

### Task 6: `ConfidenceMeter` — diverging SVG meter

**Files:** Create `dashboard/components/ConfidenceMeter.tsx`

- [ ] **Step 1: Implement `dashboard/components/ConfidenceMeter.tsx`**

```tsx
export function ConfidenceMeter({ probOver, lean }: { probOver: number | null; lean: string }) {
  if (probOver == null) return <span className="text-faint">—</span>;
  const pct = Math.max(0, Math.min(1, probOver)) * 100;
  const over = pct >= 50;
  const left = over ? 50 : pct;
  const width = Math.abs(pct - 50);
  const fill = lean === "UNDER" ? "bg-under" : lean === "OVER" ? "bg-over" : "bg-faint";
  return (
    <div className="relative h-1.5 w-32 rounded-full bg-line" aria-label={`probability over ${pct.toFixed(0)} percent`}>
      <div className="absolute left-1/2 -top-[3px] h-[13px] w-px bg-faint" />
      <div className={`absolute h-1.5 rounded-full ${fill}`} style={{ left: `${left}%`, width: `${width}%` }} />
    </div>
  );
}
```

- [ ] **Step 2: Type-check**

Run: `cd dashboard && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add dashboard/components/ConfidenceMeter.tsx
git commit -m "feat(dashboard): diverging confidence meter"
```

---

### Task 7: `RecentFormChart` — last-15 vs line (SVG)

**Files:** Create `dashboard/components/RecentFormChart.tsx`

- [ ] **Step 1: Implement `dashboard/components/RecentFormChart.tsx`**

```tsx
import type { RecentForm } from "@/lib/types";

export function RecentFormChart({ form, line }: { form: RecentForm | null; line: number }) {
  if (!form || form.games.length === 0) {
    return <div className="text-faint text-sm">No recent games.</div>;
  }
  const games = [...form.games].reverse(); // oldest -> newest, left -> right
  const w = 520, h = 140, pad = 18;
  const maxV = Math.max(line, ...games.map((g) => g.value)) * 1.15 || 1;
  const bw = (w - pad * 2) / games.length;
  const y = (v: number) => h - pad - (v / maxV) * (h - pad * 2);
  const lineY = y(line);
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img"
         aria-label={`Last ${games.length} games vs line ${line}, over rate ${Math.round((form.over_rate_vs_current_line ?? 0) * 100)} percent`}>
      <line x1={pad} y1={lineY} x2={w - pad} y2={lineY} stroke="#8b909a" strokeDasharray="4 4" strokeWidth="1" />
      <text x={w - pad} y={lineY - 4} textAnchor="end" fontSize="11" fill="#8b909a">line {line}</text>
      {games.map((g, i) => {
        const x = pad + i * bw + bw * 0.2;
        const top = y(g.value);
        const color = g.over ? "#34d399" : "#fbbf24";
        return (
          <g key={i}>
            <rect x={x} y={top} width={bw * 0.6} height={h - pad - top} rx="2" fill={color} opacity="0.85" />
            <text x={x + bw * 0.3} y={top - 4} textAnchor="middle" fontSize="10" fill="#e5e7eb">{g.value}</text>
          </g>
        );
      })}
    </svg>
  );
}
```

- [ ] **Step 2: Type-check**

Run: `cd dashboard && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add dashboard/components/RecentFormChart.tsx
git commit -m "feat(dashboard): recent-form vs line chart"
```

---

### Task 8: `PropRow` + `PropTable`

**Files:** Create `dashboard/components/PropRow.tsx`, `dashboard/components/PropTable.tsx`

- [ ] **Step 1: Implement `dashboard/components/PropRow.tsx`**

```tsx
import type { Prop } from "@/lib/types";
import { ConfidenceMeter } from "./ConfidenceMeter";
import { leanColor, fmtProb, skipReasonLabel } from "@/lib/format";

export function PropRow({ prop, selected, onSelect }:
  { prop: Prop; selected: boolean; onSelect: (id: string) => void }) {
  const p = prop.projection;
  return (
    <button
      onClick={() => onSelect(prop.id)}
      className={`flex w-full items-center gap-4 border-b border-line px-3 py-3 text-left hover:bg-panel ${selected ? "bg-panel" : ""}`}
    >
      <span className="w-6 text-right font-mono text-sm text-faint">{prop.rank ?? "·"}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium text-zinc-100">{prop.player}</span>
        <span className="block text-xs text-faint">
          {prop.team} vs {prop.opponent} · {prop.book} · {prop.prop_type} {prop.line}
        </span>
      </span>
      {p ? (
        <>
          <ConfidenceMeter probOver={p.prob_over} lean={p.lean} />
          <span className={`w-12 text-right text-xs font-medium ${leanColor(p.lean)}`}>{p.lean === "lean" ? "lean" : p.lean}</span>
          <span className="w-9 text-right font-mono text-sm text-zinc-100">{fmtProb(p.prob_over)}</span>
        </>
      ) : (
        <span className="text-xs text-faint">{skipReasonLabel(prop.skip_reason)}</span>
      )}
    </button>
  );
}
```

- [ ] **Step 2: Implement `dashboard/components/PropTable.tsx`**

```tsx
import type { Prop } from "@/lib/types";
import { PropRow } from "./PropRow";

export function PropTable({ props, selectedId, onSelect }:
  { props: Prop[]; selectedId: string | null; onSelect: (id: string) => void }) {
  if (props.length === 0) {
    return <div className="px-3 py-10 text-center text-sm text-faint">No props match these filters.</div>;
  }
  return (
    <div className="rounded-lg border border-line">
      {props.map((p) => (
        <PropRow key={p.id} prop={p} selected={p.id === selectedId} onSelect={onSelect} />
      ))}
    </div>
  );
}
```

- [ ] **Step 3: Type-check**

Run: `cd dashboard && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 4: Commit**

```bash
git add dashboard/components/PropRow.tsx dashboard/components/PropTable.tsx
git commit -m "feat(dashboard): prop row + table"
```

---

### Task 9: `DrillDown` panel

**Files:** Create `dashboard/components/DrillDown.tsx`

- [ ] **Step 1: Implement `dashboard/components/DrillDown.tsx`**

```tsx
import type { Prop } from "@/lib/types";
import { RecentFormChart } from "./RecentFormChart";
import { leanColor, fmtProb, fmtPct } from "@/lib/format";

function Stat({ label, value, gap }: { label: string; value: React.ReactNode; gap?: boolean }) {
  return (
    <div>
      <div className="text-xs text-faint">{label}{gap && <span className="text-under"> · gap</span>}</div>
      <div className="font-mono text-sm text-zinc-100">{value}</div>
    </div>
  );
}

export function DrillDown({ prop }: { prop: Prop | null }) {
  if (!prop) {
    return <div className="rounded-lg border border-line p-6 text-sm text-faint">Select a prop to see what the model used.</div>;
  }
  if (!prop.projectable || !prop.projection) {
    return <div className="rounded-lg border border-line p-6 text-sm text-faint">{prop.player} — not rated. {prop.skip_reason}</div>;
  }
  const p = prop.projection;
  const rf = prop.recent_form;
  const inp = (prop.inputs ?? {}) as Record<string, unknown>;
  return (
    <div className="rounded-lg border border-line bg-panel p-5">
      <div className="mb-1 flex items-center justify-between">
        <h2 className="text-base font-medium text-zinc-100">{prop.player} · {prop.prop_type}</h2>
        <span className={`text-sm font-medium ${leanColor(p.lean)}`}>{p.lean} {fmtProb(p.prob_over)}</span>
      </div>
      <div className="mb-4 text-xs text-faint">{prop.team} vs {prop.opponent} · {String(inp.model ?? "")}</div>

      <div className="mb-4">
        <div className="mb-1 text-xs text-faint">
          Recent form vs line {prop.line}{rf?.over_rate_vs_current_line != null && <> · over {fmtPct(rf.over_rate_vs_current_line)} ({rf.over_count}/{rf.sample})</>}
        </div>
        <RecentFormChart form={rf} line={prop.line} />
      </div>

      <div className="grid grid-cols-3 gap-3">
        <Stat label="Projection (μ)" value={p.mu.toFixed(2)} />
        <Stat label="Variance" value={p.variance_class} />
        {"k_pct" in inp && <Stat label="K rate" value={fmtPct(inp.k_pct as number, 1)} />}
        {"expected_ip" in inp && <Stat label="Expected IP" value={String(inp.expected_ip)} />}
        {"per_pa_rate" in inp && <Stat label="Per-PA rate" value={String(inp.per_pa_rate)} />}
        {"park_factor" in inp && <Stat label="Park factor" value={String(inp.park_factor)} />}
        {"games_sampled" in inp && <Stat label="Games sampled" value={String(inp.games_sampled)} />}
        {prop.splits && <Stat label="Home / away avg" value={`${prop.splits.home.avg} / ${prop.splits.away.avg}`} />}
        <Stat label="Opponent" value={prop.opponent_context ? "see panel" : "—"} gap={!prop.opponent_context} />
        <Stat label="Weather" value={prop.conditions ? "see panel" : "—"} gap={!prop.conditions} />
      </div>

      <div className="mt-4 border-t border-line pt-3 text-xs text-faint">
        Line {prop.line} shown to you here, withheld from the export — the skill reasons blind.
      </div>
    </div>
  );
}
```

- [ ] **Step 2: Type-check**

Run: `cd dashboard && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add dashboard/components/DrillDown.tsx
git commit -m "feat(dashboard): drill-down panel (inputs, chart, splits, gaps)"
```

---

### Task 10: Header, SummaryBar, ViewToggle, Filters, ExportButton

**Files:** Create `dashboard/components/{Header,SummaryBar,ViewToggle,Filters,ExportButton}.tsx`

- [ ] **Step 1: `dashboard/components/SummaryBar.tsx`**

```tsx
export function SummaryBar({ counts }: { counts: Record<string, number> }) {
  const item = (label: string, key: string) =>
    counts[key] != null ? (
      <span>
        <span className="font-mono text-zinc-100">{counts[key].toLocaleString()}</span>{" "}
        <span className="text-faint">{label}</span>
      </span>
    ) : null;
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {item("sourced", "merged_deduped")}
      {item("rated", "projectable")}
      {item("in focus", "in_focus")}
    </div>
  );
}
```

- [ ] **Step 2: `dashboard/components/ExportButton.tsx`**

```tsx
"use client";
import { useState } from "react";
import type { Prop } from "@/lib/types";
import { buildExport } from "@/lib/exportList";

export function ExportButton({ props }: { props: Prop[] }) {
  const [includeLines, setIncludeLines] = useState(false);
  const [msg, setMsg] = useState("");
  const rated = props.filter((p) => p.projectable);

  async function onExport() {
    const data = JSON.stringify(buildExport(props, includeLines), null, 2);
    try {
      await navigator.clipboard.writeText(data);
      setMsg(`Copied ${rated.length} props${includeLines ? "" : " · lines withheld"}`);
    } catch {
      const blob = new Blob([data], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "edge-export.json";
      a.click();
      setMsg("Downloaded edge-export.json");
    }
    setTimeout(() => setMsg(""), 2500);
  }

  return (
    <div className="flex items-center gap-3">
      <label className="flex items-center gap-1 text-xs text-faint">
        <input type="checkbox" checked={includeLines} onChange={(e) => setIncludeLines(e.target.checked)} />
        include lines
      </label>
      <button onClick={onExport} className="rounded-md bg-zinc-100 px-3 py-1.5 text-sm font-medium text-zinc-900 hover:bg-white">
        Export focus ({rated.length})
      </button>
      {msg && <span className="text-xs text-over">{msg}</span>}
    </div>
  );
}
```

- [ ] **Step 3: `dashboard/components/Header.tsx`**

```tsx
"use client";
import { useRouter } from "next/navigation";
import type { Board } from "@/lib/types";
import { ExportButton } from "./ExportButton";

export function Header({ board, exportProps }: { board: Board; exportProps: Board["props"] }) {
  const router = useRouter();
  const when = new Date(board.generated_at).toLocaleString();
  return (
    <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <div className="text-xl font-medium text-zinc-100">The Edge</div>
        <div className="text-xs text-faint">MLB prop board · scanned {when}</div>
      </div>
      <div className="flex items-center gap-3">
        <button onClick={() => router.refresh()} className="rounded-md border border-line px-3 py-1.5 text-sm text-zinc-200 hover:bg-panel">
          Refresh
        </button>
        <ExportButton props={exportProps} />
      </div>
    </header>
  );
}
```

(Note: the **Scan** trigger — dispatching a fresh cloud scan — is wired in Phase C. In Phase B, Refresh re-reads the published board.)

- [ ] **Step 4: `dashboard/components/ViewToggle.tsx`**

```tsx
export type View = "focus" | "board";

export function ViewToggle({ view, onChange, boardCount }:
  { view: View; onChange: (v: View) => void; boardCount: number }) {
  const tab = (v: View, label: string) => (
    <button
      onClick={() => onChange(v)}
      className={`pb-2 text-sm ${view === v ? "border-b-2 border-zinc-100 font-medium text-zinc-100" : "text-faint"}`}
    >
      {label}
    </button>
  );
  return (
    <div className="flex gap-5 border-b border-line">
      {tab("focus", "Focus")}
      {tab("board", `Board · ${boardCount.toLocaleString()}`)}
    </div>
  );
}
```

- [ ] **Step 5: `dashboard/components/Filters.tsx`**

```tsx
import type { Prop } from "@/lib/types";
import type { FilterState } from "@/lib/filters";

const uniq = (xs: (string | null)[]) => Array.from(new Set(xs.filter(Boolean) as string[])).sort();

export function Filters({ all, value, onChange }:
  { all: Prop[]; value: FilterState; onChange: (f: FilterState) => void }) {
  const books = uniq(all.map((p) => p.book));
  const types = uniq(all.map((p) => p.prop_type));
  const sel = "rounded-md border border-line bg-panel px-2 py-1 text-xs text-zinc-200";
  return (
    <div className="flex flex-wrap items-center gap-2 py-3">
      <input
        className={sel} placeholder="Search player…" value={value.query}
        onChange={(e) => onChange({ ...value, query: e.target.value })}
      />
      <select className={sel} value={value.book ?? ""} onChange={(e) => onChange({ ...value, book: e.target.value || null })}>
        <option value="">All books</option>
        {books.map((b) => <option key={b} value={b}>{b}</option>)}
      </select>
      <select className={sel} value={value.propType ?? ""} onChange={(e) => onChange({ ...value, propType: e.target.value || null })}>
        <option value="">All props</option>
        {types.map((t) => <option key={t} value={t}>{t}</option>)}
      </select>
      <label className="flex items-center gap-1 text-xs text-faint">
        <input type="checkbox" checked={value.ratedOnly} onChange={(e) => onChange({ ...value, ratedOnly: e.target.checked })} />
        rated only
      </label>
    </div>
  );
}
```

- [ ] **Step 6: Type-check + commit**

Run: `cd dashboard && npx tsc --noEmit`
Expected: no errors.

```bash
git add dashboard/components/SummaryBar.tsx dashboard/components/ExportButton.tsx \
  dashboard/components/Header.tsx dashboard/components/ViewToggle.tsx dashboard/components/Filters.tsx
git commit -m "feat(dashboard): header, summary, view toggle, filters, export button"
```

---

### Task 11: `DashboardShell` + `page.tsx` (assemble + verify)

**Files:** Create `dashboard/components/DashboardShell.tsx`; replace `dashboard/app/page.tsx`

- [ ] **Step 1: Implement `dashboard/components/DashboardShell.tsx`**

```tsx
"use client";
import { useMemo, useState } from "react";
import type { Board } from "@/lib/types";
import { EMPTY_FILTERS, filterProps, sortProps, type FilterState, type SortKey } from "@/lib/filters";
import { Header } from "./Header";
import { SummaryBar } from "./SummaryBar";
import { ViewToggle, type View } from "./ViewToggle";
import { Filters } from "./Filters";
import { PropTable } from "./PropTable";
import { DrillDown } from "./DrillDown";

export function DashboardShell({ board }: { board: Board }) {
  const [view, setView] = useState<View>("focus");
  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const focusProps = useMemo(() => board.props.filter((p) => p.in_focus), [board]);
  const sortKey: SortKey = view === "focus" ? "rank" : "prob_over";

  const rows = useMemo(() => {
    const base = view === "focus" ? focusProps : filterProps(board.props, filters);
    return sortProps(base, sortKey);
  }, [view, focusProps, board, filters, sortKey]);

  const selected = useMemo(
    () => board.props.find((p) => p.id === selectedId) ?? rows[0] ?? null,
    [board, selectedId, rows]
  );

  return (
    <main className="mx-auto max-w-6xl px-5 py-8">
      <Header board={board} exportProps={focusProps} />
      <div className="mb-5"><SummaryBar counts={board.source_counts} /></div>
      <ViewToggle view={view} onChange={setView} boardCount={board.props.length} />
      {view === "board" && <Filters all={board.props} value={filters} onChange={setFilters} />}
      <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(380px,440px)]">
        <PropTable props={rows} selectedId={selected?.id ?? null} onSelect={setSelectedId} />
        <DrillDown prop={selected} />
      </div>
    </main>
  );
}
```

- [ ] **Step 2: Replace `dashboard/app/page.tsx`**

```tsx
import { loadBoard } from "@/lib/board";
import { DashboardShell } from "@/components/DashboardShell";

export const dynamic = "force-dynamic"; // always read the latest board

export default async function Page() {
  const board = await loadBoard();
  return <DashboardShell board={board} />;
}
```

- [ ] **Step 3: Full type-check + unit tests**

Run: `cd dashboard && npx tsc --noEmit && npx vitest run`
Expected: no type errors; all unit tests pass (board, format, filters, exportList).

- [ ] **Step 4: Visual verification (your machine)**

Run: `cd dashboard && npm run dev`, open `http://localhost:3000`. Confirm against the fixture:
- Focus view lists Hunter Brown (OVER .88) and Tyler Phillips (UNDER .08) with the diverging meters leaning opposite ways.
- Clicking a row opens the drill-down: the recent-form chart draws bars vs the dashed line, inputs show (K rate, expected IP, games), opponent/weather show "—  · gap".
- Switch to Board: the third prop ("Some Hitter", Home Runs) appears muted with "No model for this prop yet"; filters (book/type/search/rated-only) work.
- Export focus → clipboard; paste into a scratch file and confirm there is **no `line`** field; tick "include lines" and confirm it appears.

- [ ] **Step 5: Production build sanity**

Run: `cd dashboard && npm run build`
Expected: build completes with no type/lint errors.

- [ ] **Step 6: Commit**

```bash
git add dashboard/components/DashboardShell.tsx dashboard/app/page.tsx
git commit -m "feat(dashboard): assemble shell + page, render board"
```

---

### Task 12: Deploy notes + env wiring

**Files:** Create `dashboard/README.md`; modify root `README.md`

- [ ] **Step 1: Create `dashboard/README.md`**

```markdown
# The Edge — Dashboard

Next.js dashboard for `board.json`. Reads the published board from Vercel Blob in
production, falls back to `fixtures/sample_board.json` in dev.

## Local
    npm install
    npm run dev          # http://localhost:3000 (uses the fixture)
    npm run test         # vitest (pure logic)
    npm run build

## Deploy (one-time, in the Vercel dashboard)
1. Add New → Project → import this repo. Set **Root Directory = `dashboard`**.
2. Create a Blob store; copy the store's public base URL.
3. Set the project env var `BOARD_BLOB_URL` to `<base-url>/board.json`.
4. Redeploy. The dashboard now reads the live board; `python -m edge.scan --publish`
   (with `BLOB_READ_WRITE_TOKEN`) refreshes it.

The **Scan** (cloud-trigger) button is added in Phase C; in Phase B the Refresh
button re-reads the published board.
```

- [ ] **Step 2: Add a pointer in the root `README.md` (under Daily flow, after the scan step)**

```markdown
2. **Dashboard** — `dashboard/` (Next.js). `cd dashboard && npm run dev` to view tonight's
   board, ratings, and the inputs behind them, and to export the blind focus list for the
   v3.0 skill. Deploys to Vercel; reads `board.json` from Blob (falls back to a fixture).
```

- [ ] **Step 3: Commit**

```bash
git add dashboard/README.md README.md
git commit -m "docs(dashboard): local + deploy runbook"
```

---

## Self-Review

**Spec coverage (Phase B scope):**
- §6.1 aesthetic (toned-down terminal) → Task 1 theme tokens, muted classes, no gradient/glow. ✅
- §6.2 views (Focus default, Board, filters, confidence meter, muted skip rows) → Tasks 6, 8, 10, 11. ✅
- §6.3 drill-down (projection, recent-form-vs-line chart, inputs, splits, opponent/conditions slots as gaps, data gaps) → Tasks 7, 9. ✅
- §6.4 export (default focus, lines withheld, opt-in toggle, clipboard + download) → Tasks 5, 10. ✅
- §6.5 lexicon/states (board/focus/book/lean; empty "No props match"; muted skip labels) → Tasks 3, 8, 10. ✅
- Reads the Phase A `board.json` contract with a fixture fallback → Task 2. ✅
- Scan-trigger button → deferred to Phase C (noted in Header + dashboard README). ✅ (intentional)

**Placeholders:** none — every step has complete code or an exact command.

**Type/name consistency:** `Board`/`Prop`/`Projection`/`RecentForm`/`Splits`/`Lean` (types.ts) used across all components; `loadBoard()`, `filterProps`/`sortProps`/`FilterState`/`EMPTY_FILTERS`/`SortKey`, `leanColor`/`fmtProb`/`fmtPct`/`skipReasonLabel`, `buildExport(props, includeLines)`, `ConfidenceMeter({probOver, lean})`, `RecentFormChart({form, line})`, `ViewToggle` `View` type — all referenced consistently. Theme colors (`bg`/`panel`/`line`/`muted`/`faint`/`over`/`under`) defined once in `tailwind.config.ts` and used by class everywhere.

**Note:** `npm install`, `npm run dev`, and the production build run on your machine (the sandbox can't install the Node toolchain reliably). The pure-logic Vitest tests (Tasks 2–5) are the automated safety net; the components are verified in Step 11.4 against the fixture.
