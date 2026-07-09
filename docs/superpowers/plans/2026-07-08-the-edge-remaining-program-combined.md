# The Edge — Remaining Program (Combined) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the remaining three-feed program in one sequential run: Phase 1 unblocks the DK/PrizePicks scrapers (TLS impersonation), Phase 2 restructures the dashboard into feed workspaces (Program §A), Phase 3 builds the local Live EV engine + workspace (Program §C).

**How to read this document:** it combines three previously separate plans as **phases**. Task numbering is LOCAL to each phase — "Task 3" inside Phase 2 means Phase 2's Task 3. Every phase is fully self-contained; execute strictly in phase order (Phase 3 imports `edge/data/http.py` from Phase 1 and fills the Live workspace shell from Phase 2). This file supersedes the three individual plan files (same content, kept for history).

## Master constraints (apply to every phase)

- Execute phases in order: 1 → 2 → 3. Within a phase, tasks in order. Merge each phase's PR(s) before starting the next phase.
- **Checkpoints (stop and wait for the user):** end of Phase 1 Task 2 (PR-1), end of Phase 2 Task 5 (its PR), end of Phase 3 Task 5 (PR-1) and Task 7 (PR-2) — i.e., every `gh pr create` is followed by user review before `gh pr merge`.
- Any `npx vercel --prod` deploy or Vercel env change needs the user's explicit OK.
- Empirical-discovery honesty everywhere: adjust parser + fixture together to real API shapes; if blocked or unidentifiable, stop and report — never invent alternative endpoints.
- Full suites before every PR: `python -m pytest tests/ -q`; in `dashboard/`: `npx vitest run` + `npx tsc --noEmit` (+ `npx next build` for dashboard-touching phases).
- Load the `agent-skills:frontend-ui-engineering` skill before Phase 2 Tasks 4–5 and Phase 3 Task 6.
- Conventional commits, no `Co-Authored-By` trailer.
- Phase-specific constraints follow inside each phase and also apply there.

---

## Phase 1: Scraper Unblock (DK + PrizePicks)
**Goal:** Unblock the two 403-ing sources (DraftKings from CI, PrizePicks from CI/local) by routing their fetchers through a Chrome-TLS-impersonating HTTP helper (`curl_cffi`), with automatic fallback to plain `requests`.

**Architecture:** One new module `edge/data/http.py` exposing `get(...)` — tries `curl_cffi` with `impersonate="chrome"` (defeats TLS/JA3-fingerprint bot walls, the mechanism behind both 403s), falls back to plain `requests` when the package is missing or the impersonated call itself 403s. Only the two blocked fetchers switch to it; working sources (Pinnacle, FanDuel, Underdog) stay untouched. All existing fail-soft behavior is preserved — if impersonation doesn't beat a block, the source stays a dead chip exactly as today.

**Tech Stack:** Python 3.12 · `curl_cffi` (pip, free, prebuilt wheels for Windows + ubuntu runners) · pytest.

### Phase 1 constraints

- Free-only; read-only GETs; low frequency — unchanged. This plan changes *how* requests are sent, not what or how often.
- **Empirical outcome, stated honestly:** curl_cffi defeats TLS-fingerprint tiers, not JS-challenge tiers. Success = the health chip flips green; failure = today's behavior, zero regression. Record per-source outcomes (local + CI) in the PR body. Do NOT escalate to proxies, headless browsers, or header roulette if it still 403s — stop and report.
- Parsers are untouched; only fetcher transport changes. All existing tests must keep passing.
- Tests: `python -m pytest tests/ -q`. Conventional commits, no `Co-Authored-By`. One PR: branch `fix/scraper-unblock`.

---

### Task 1: `edge/data/http.py` — impersonating GET with fallback

**Files:**
- Create: `edge/data/http.py`
- Modify: `requirements.txt`
- Test: `tests/data/test_http.py`

**Interfaces:**
- Produces: `get(url, params=None, headers=None, timeout=25)` → a response object exposing `.status_code`, `.json()`, `.raise_for_status()` (both `curl_cffi` and `requests` responses satisfy this). Module-level `cffi_requests` (None when uninstalled) and `plain_requests` kept as module attributes so tests can monkeypatch.

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b fix/scraper-unblock
```

Create `tests/data/test_http.py`:

```python
import edge.data.http as http


class _Resp:
    def __init__(self, status):
        self.status_code = status

    def raise_for_status(self):
        pass


class _Fake:
    """Stand-in for a requests-like module; records calls."""
    def __init__(self, status):
        self.status = status
        self.calls = []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return _Resp(self.status)


def test_uses_impersonation_when_available_and_not_blocked(monkeypatch):
    cffi, plain = _Fake(200), _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", cffi)
    monkeypatch.setattr(http, "plain_requests", plain)
    r = http.get("https://x.test/a", params={"q": 1})
    assert r.status_code == 200
    assert len(cffi.calls) == 1 and plain.calls == []
    assert cffi.calls[0][1]["impersonate"] == "chrome"


def test_falls_back_to_plain_when_impersonated_call_403s(monkeypatch):
    cffi, plain = _Fake(403), _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", cffi)
    monkeypatch.setattr(http, "plain_requests", plain)
    r = http.get("https://x.test/a")
    assert r.status_code == 200
    assert len(cffi.calls) == 1 and len(plain.calls) == 1
    assert "impersonate" not in plain.calls[0][1]


def test_falls_back_when_curl_cffi_not_installed(monkeypatch):
    plain = _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", None)
    monkeypatch.setattr(http, "plain_requests", plain)
    assert http.get("https://x.test/a").status_code == 200
    assert len(plain.calls) == 1


def test_falls_back_when_impersonated_call_raises(monkeypatch):
    class _Boom:
        def get(self, url, **kw):
            raise RuntimeError("tls error")
    plain = _Fake(200)
    monkeypatch.setattr(http, "cffi_requests", _Boom())
    monkeypatch.setattr(http, "plain_requests", plain)
    assert http.get("https://x.test/a").status_code == 200
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_http.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'edge.data.http'`.

- [ ] **Step 3: Implement `edge/data/http.py`**

```python
"""HTTP transport for bot-walled sources. DK and PrizePicks 403 plain-requests
clients by TLS/JA3 fingerprint (Akamai / PerimeterX tiers); curl_cffi's Chrome
impersonation defeats the fingerprint tier. Falls back to plain requests when
curl_cffi is missing, errors, or is itself blocked — so behavior is never worse
than today, and call sites keep their existing fail-soft handling."""
try:
    from curl_cffi import requests as cffi_requests
except ImportError:          # optional dependency; plain requests still works
    cffi_requests = None

import requests as plain_requests


def get(url, params=None, headers=None, timeout=25):
    if cffi_requests is not None:
        try:
            r = cffi_requests.get(url, params=params, headers=headers,
                                  timeout=timeout, impersonate="chrome")
            if r.status_code != 403:
                return r
        except Exception:
            pass
    return plain_requests.get(url, params=params, headers=headers, timeout=timeout)
```

Append to `requirements.txt`:

```
curl_cffi>=0.7
```

- [ ] **Step 4: Install + run**

Run: `pip install -r requirements.txt` then `python -m pytest tests/data/test_http.py -q`
Expected: ALL PASS.

- [ ] **Step 5: Commit**

```bash
git add edge/data/http.py tests/data/test_http.py requirements.txt
git commit -m "feat(scrape): Chrome-TLS-impersonating GET with plain-requests fallback"
```

---

### Task 2: Route the two blocked fetchers through it

**Files:**
- Modify: `edge/data/dk.py` (fetcher only)
- Modify: `edge/data/prizepicks.py` (fetcher only)

**Interfaces:**
- Consumes: `edge.data.http.get` (Task 1). Parsers, signatures, and all call sites unchanged.

- [ ] **Step 1: Swap the transports**

`edge/data/dk.py` — replace `import requests` with `from edge.data import http`, and in `fetch_dk_props` replace `requests.get(...)` with `http.get(...)` (same args).

`edge/data/prizepicks.py` — replace `import requests` with `from edge.data import http`, and in `fetch_board` replace `requests.get(API, params=..., headers=HEADERS, timeout=25)` with `http.get(API, params=..., headers=HEADERS, timeout=25)`.

(Leave `pinnacle.py`, `fanduel.py`, `underdog.py` on plain `requests` — they work; don't touch what works.)

- [ ] **Step 2: Full suite + live probes (local)**

Run: `python -m pytest tests/ -q` — ALL PASS (parsers untouched; fetchers aren't unit-tested).
Probe PP (403'd locally before — this is the direct test):
`python -c "from edge.data.prizepicks import fetch_board; b=fetch_board(); print('PP props:', len(b))"`
Probe DK:
`python -c "from edge.data.dk import fetch_dk_props; r=fetch_dk_props(); print('DK rows:', len(r))"`
Expected: row counts (unblocked) or 403 (fingerprint wasn't the only wall) — record both outcomes verbatim for the PR body.

- [ ] **Step 3: Commit + PR**

```bash
git add edge/data/dk.py edge/data/prizepicks.py
git commit -m "fix(scrape): route DK + PrizePicks fetchers through TLS impersonation"
git push -u origin fix/scraper-unblock
gh pr create --title "fix: unblock DK + PrizePicks scrapers via TLS impersonation" --body "curl_cffi chrome impersonation with plain-requests fallback; only the two 403-ing fetchers switch transports. Local probe results: <fill in>. CI results added after merge."
```

---

### Task 3: Prove it from CI

- [ ] **Step 1: Merge, then trigger both consumers**

```bash
gh pr merge --merge
gh workflow run ev.yml
gh workflow run scan.yml
```

- [ ] **Step 2: Read the health lines** (~2 min later)

`gh run list --workflow=ev.yml --limit 1` → success; `gh run view --log | grep "ev_board:"` → note `dk=True/False`.
`gh run list --workflow=scan.yml --limit 1` → success; scan log should show PrizePicks sourcing rather than the skip warning.

- [ ] **Step 3: Record the outcome**

Comment on the merged PR with the CI truth table (dk / prizepicks × local / CI). If either is still blocked: that's the recorded ceiling for free transport-level fixes — the parking lot's next rung (Playwright-fetch experiment) only gets built if the EV feed's ROI ever justifies it. Do not build it now.

---

### Out of scope

Proxies (cost money), headless-browser fetching (heavy; parking lot), touching working sources, retry loops (the 30-min cadence IS the retry).

---

## Phase 2: Dashboard Redesign (Program §A)
**Goal:** Reorganize the dashboard around three feed workspaces (Reasoning / Market EV / Live) plus shared Ledger and Eval, with a left sidebar, URL-hash navigation, feed accent colors, a CLV-into-Eval fold, and an always-visible status bar whose robot-health dots derive from data freshness.

**Architecture:** Pure additions first (nav codec, health derivation — both fixture-tested), then a thin `/api/health` aggregator with a 60s in-memory cache, then the component restructure: `DashboardShell` swaps its `View` string for `{feed, sub}` synced to `window.location.hash`; `ViewToggle` is replaced by `Sidebar` (feeds) + `ReasoningTabs` (Focus/Board/Builder inside the Reasoning workspace). **Reorganization, not re-theming** — every existing component (PropTable, FeaturedProp, MatchupPanel, Builder, Ledger, ClvPanel, EvalPanel, MarketEv) moves house unmodified.

**Tech Stack:** TypeScript 5.5 / Next.js 14 App Router / React 18 / Tailwind (existing custom palette) / Vitest.

### Phase 2 constraints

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

### Out of scope

Live workspace content (Live EV plan replaces `LiveOffline`). Per-feed Eval panels (needs settled per-feed data). Re-theming, animation, or component-internal redesigns. Today-P/L in the status bar counts settled slips only (pending slips aren't P/L yet).

---

## Phase 3: Live EV Feed (Program §C)
**Goal:** A local game-night engine (`python -m edge.live_run_cli`) that polls Underdog's live lines + the book scrapers on a ~12s tick, reuses Feed 2's devig engine to open/expire live edge alerts (+4.0 pt threshold) with GUMBO game-state context, archives everything to SQLite, and serves a Live workspace in the locally-run dashboard — every logged bet tagged `Feed = live-ev`.

**Architecture:** Everything reuses what exists: `edge/ev.py` for devig/consensus/join (verbatim), the book scrapers from Feed 2, `edge/data/http.get` from Phase 1, the Live workspace shell from Phase 2. New parts are pure and small: a live-line filter on the Underdog parser (behavior-preserving refactor), a GUMBO live-feed parser, an alert-lifecycle module, a SQLite archive module, the polling CLI, and a file-reading `/api/live` + `LiveBoard` component. No cloud writes on the fast clock — the deployed site keeps showing the offline state.

**Tech Stack:** Python 3.12 stdlib (`sqlite3`) + requests/curl_cffi · MLB StatsAPI GUMBO (`/api/v1.1/game/{pk}/feed/live`) · TypeScript 5.5 / Next.js 14 / Vitest.

### Phase 3 constraints

- Spec: `docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md` §C (+ §C3's honest expectations — they're the point).
- **Prerequisites, in order:** Phase 1 (provides `edge.data.http`) and Phase 2 (provides the Live workspace + `LiveOffline`, which this phase's Task 6 swaps for `LiveBoard`) must be merged first.
- **Free-only; local-only fast clock.** The engine runs on the user's PC during game hours; it writes `live_board.json` + `live/YYYY-MM-DD.db` at the repo root; NOTHING live is pushed to Blob/cloud. The deployed site always shows the offline state.
- **Manual execution only.** The system surfaces alerts; the user's thumb places bets in the app. A log action records to the Bets table with `feed: "live-ev"` — it never places anything.
- Live alert threshold `LIVE_HIGHLIGHT = 0.04` (+4.0 pts — live holds are fatter than pregame; tunable constant). Exact line match required, same as Feed 2.
- **Empirical discovery honesty (Tasks 1, 4):** Underdog's live-entry flagging and the books' in-play payloads are verified against real responses during a live game window. Adjust parser + fixture together to the real shape; if live entries can't be identified, stop and report — do NOT guess a flag key into production.
- All Python archives are append-only; the SQLite file is the evaluation record (spec: no conclusions before 50 settled `live-ev` slips AND archive-confirmed alert validity).
- Commands from repo root; Windows shell. Tests: `python -m pytest tests/ -q` · `cd dashboard` + `npx vitest run` + `npx tsc --noEmit`. Conventional commits, no `Co-Authored-By`.
- PR-1 = Tasks 1–5 (branch `feat/live-engine`), PR-2 = Tasks 6–7 (branch `feat/live-board`), Task 8 = verify + deploy + first live night.
- Ignore rules: add `live_board.json` and `live/` to `.gitignore` in Task 4's commit.

---

### Task 1: Underdog live-line parsing (behavior-preserving refactor + live filter)

**Files:**
- Modify: `edge/data/underdog.py`
- Test: `tests/data/test_underdog.py` (append)

**Interfaces:**
- Produces: `parse_live_lines(payload) -> list[prop]` — same normalized prop shape as `parse_over_unders` (player/prop_type/line/platform/team/opponent/odds) but ONLY entries flagged live, each with `"live": True` added. `fetch_live_board() -> list[prop]` (same endpoint; live entries ride the same v5 payload).
- Refactor rule: `parse_over_unders(payload)` behavior must not change — all existing tests in `tests/data/test_underdog.py` keep passing untouched. Internally both parsers share one `_props(payload, keep)` walker; live detection = `_is_live(line, ou)` checking, tolerantly, `line["live"]`, `ou["live"]`, or `ou["live_event"]` truthiness (the real key is confirmed in Task 8's live-window probe and this predicate narrowed to it).

- [ ] **Step 1: Branch + failing tests**

```bash
git checkout main
git pull
git checkout -b feat/live-engine
```

Append to `tests/data/test_underdog.py` (reuse the file's existing payload fixture helper; extend it so one line carries a live flag — the snippet below builds a minimal standalone payload if no helper fits):

```python
from edge.data.underdog import parse_live_lines, parse_over_unders


def _live_payload():
    return {
        "players": [{"id": "p1", "sport_id": "MLB", "first_name": "Kevin", "last_name": "Gausman"},
                    {"id": "p2", "sport_id": "MLB", "first_name": "Riley", "last_name": "Greene"}],
        "appearances": [{"id": "a1", "player_id": "p1", "match_id": 9, "team_id": "t1"},
                        {"id": "a2", "player_id": "p2", "match_id": 9, "team_id": "t2"}],
        "games": [{"id": 9, "matchup_text": "TOR @ DET", "home_team_id": "t2", "away_team_id": "t1"}],
        "over_under_lines": [
            {"stat_value": 7.5, "over_under": {"category": "player_prop", "live": True,
                "appearance_stat": {"appearance_id": "a1", "display_stat": "Strikeouts"}},
             "options": [{"choice": "higher", "american_price": -110, "payout_multiplier": 1.0},
                         {"choice": "lower", "american_price": -120, "payout_multiplier": 1.0}]},
            {"stat_value": 1.5, "over_under": {"category": "player_prop",
                "appearance_stat": {"appearance_id": "a2", "display_stat": "Total Bases"}},
             "options": [{"choice": "higher", "american_price": -130, "payout_multiplier": 1.0}]},
        ],
    }


def test_parse_live_lines_keeps_only_live_flagged_entries():
    live = parse_live_lines(_live_payload())
    assert len(live) == 1
    assert live[0]["player"] == "Kevin Gausman"
    assert live[0]["line"] == 7.5
    assert live[0]["live"] is True
    assert live[0]["odds"]["over"]["american"] == -110


def test_parse_over_unders_still_returns_everything_without_live_marker():
    allp = parse_over_unders(_live_payload())
    assert len(allp) == 2
    assert all("live" not in p for p in allp)
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_underdog.py -q` — new tests FAIL (`parse_live_lines` missing); existing tests still pass.

- [ ] **Step 3: Refactor + implement in `edge/data/underdog.py`**

Rename the body of `parse_over_unders` to a private walker with a `keep` predicate, then define both public parsers over it (the walker body is the CURRENT `parse_over_unders` loop verbatim, with two marked insertions):

```python
def _is_live(line, ou):
    """Live-entry detection. Tolerant across the key spellings seen in UD payloads;
    narrowed to the confirmed key after the first real live-window probe (Task 8)."""
    return bool(line.get("live") or ou.get("live") or ou.get("live_event"))


def _props(payload, keep):
    players = {p["id"]: p for p in payload.get("players", [])}
    apps = {a["id"]: a for a in payload.get("appearances", [])}
    games = {str(g["id"]): g for g in payload.get("games", [])}
    props = []
    for line in payload.get("over_under_lines", []):
        ou = line.get("over_under") or {}
        if ou.get("category") != "player_prop":
            continue
        if not keep(line, ou):                                   # <- insertion 1
            continue
        astat = ou.get("appearance_stat") or {}
        app = apps.get(astat.get("appearance_id"))
        if not app:
            continue
        player = players.get(app.get("player_id"))
        if not player or player.get("sport_id") != "MLB":
            continue
        name = f"{player.get('first_name', '')} {player.get('last_name', '')}".strip()
        line_val = line.get("stat_value")
        if not name or line_val is None:
            continue
        team, opponent = _team_and_opponent(app, games)
        props.append(normalize_prop(
            player=name,
            prop_type=canonical_stat(astat.get("display_stat")),
            line=line_val,
            platform="Underdog",
            team=team,
            opponent=opponent,
            odds=_parse_odds(line.get("options")),
        ))
    return props


def parse_over_unders(payload):
    """Turn an Underdog over_under_lines payload into normalized MLB props."""
    return _props(payload, keep=lambda line, ou: True)


def parse_live_lines(payload):
    """Only the live/in-game entries, marked live=True — Feed 3's board."""
    out = _props(payload, keep=_is_live)
    for p in out:                                                # <- insertion 2
        p["live"] = True
    return out


def fetch_live_board():
    from edge.data import http
    r = http.get(API_V5, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return parse_live_lines(r.json())
```

(Keep the existing `fetch_board()` untouched on plain `requests` — it works.)

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_underdog.py -q` — ALL PASS (old + new).

```bash
git add edge/data/underdog.py tests/data/test_underdog.py
git commit -m "feat(live): Underdog live-line parser (behavior-preserving walker refactor)"
```

---

### Task 2: GUMBO live-feed parser

**Files:**
- Modify: `edge/data/mlb.py` (append)
- Test: `tests/data/test_mlb.py` (append)

**Interfaces:**
- Produces: `parse_live_state(feed) -> dict` — `{game_pk, abstract_state, inning, half, outs, batter, pitcher, pitcher_pitch_count, player_stats}` where `player_stats` maps **lowercased full name** → `{"strikeOuts": int, "hits": int, "totalBases": int, "numberOfPitches": int|None}` merged from both teams' boxscores (pitching Ks for pitchers, batting for hitters — pitcher strikeOuts come from the pitching stat line); `fetch_live_feed(game_pk) -> dict` (GET `https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live`).
- Name-keyed (not id-keyed) because the join target is DFS prop rows, which carry names — same matching convention as everywhere else (`pick_key` uses names).

- [ ] **Step 1: Write the failing tests** (append to `tests/data/test_mlb.py`)

```python
from edge.data.mlb import parse_live_state

GUMBO = {"gamePk": 777, "gameData": {"status": {"abstractGameState": "Live"}},
 "liveData": {
   "linescore": {"currentInning": 6, "inningHalf": "Bottom", "outs": 2},
   "plays": {"currentPlay": {"matchup": {
       "batter": {"id": 2, "fullName": "Riley Greene"},
       "pitcher": {"id": 1, "fullName": "Kevin Gausman"}}}},
   "boxscore": {"teams": {
     "away": {"players": {"ID1": {"person": {"fullName": "Kevin Gausman"},
                                  "stats": {"pitching": {"strikeOuts": 7, "numberOfPitches": 82}}}}},
     "home": {"players": {"ID2": {"person": {"fullName": "Riley Greene"},
                                  "stats": {"batting": {"hits": 2, "totalBases": 5}}}}},
   }},
 }}


def test_parse_live_state_reads_situation_and_matchup():
    s = parse_live_state(GUMBO)
    assert s["game_pk"] == 777 and s["abstract_state"] == "Live"
    assert (s["inning"], s["half"], s["outs"]) == (6, "Bottom", 2)
    assert s["batter"] == "Riley Greene" and s["pitcher"] == "Kevin Gausman"
    assert s["pitcher_pitch_count"] == 82


def test_parse_live_state_player_stats_keyed_by_lower_name():
    stats = parse_live_state(GUMBO)["player_stats"]
    assert stats["kevin gausman"]["strikeOuts"] == 7
    assert stats["riley greene"]["hits"] == 2
    assert stats["riley greene"]["totalBases"] == 5


def test_parse_live_state_tolerates_empty():
    s = parse_live_state({})
    assert s["player_stats"] == {} and s["inning"] is None
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/data/test_mlb.py -q` — FAIL (import).

- [ ] **Step 3: Implement in `edge/data/mlb.py`** (append)

```python
LIVE_FEED_URL = "https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live"


def parse_live_state(feed):
    """GUMBO live feed -> the slice the live engine needs: situation, current
    matchup, and per-player counting stats keyed by lowercased full name (the
    join target is DFS prop rows, which carry names)."""
    live = feed.get("liveData") or {}
    ls = live.get("linescore") or {}
    matchup = (((live.get("plays") or {}).get("currentPlay")) or {}).get("matchup") or {}
    stats = {}
    pitcher_pitches = None
    for side in ((live.get("boxscore") or {}).get("teams") or {}).values():
        for entry in (side.get("players") or {}).values():
            name = str(((entry.get("person") or {}).get("fullName")) or "").lower().strip()
            if not name:
                continue
            st = entry.get("stats") or {}
            pitching, batting = st.get("pitching") or {}, st.get("batting") or {}
            stats[name] = {
                "strikeOuts": pitching.get("strikeOuts", batting.get("strikeOuts", 0)),
                "hits": batting.get("hits", 0),
                "totalBases": batting.get("totalBases", 0),
                "numberOfPitches": pitching.get("numberOfPitches"),
            }
    pitcher = ((matchup.get("pitcher") or {}).get("fullName"))
    if pitcher:
        pitcher_pitches = (stats.get(pitcher.lower().strip()) or {}).get("numberOfPitches")
    return {
        "game_pk": feed.get("gamePk"),
        "abstract_state": (((feed.get("gameData") or {}).get("status")) or {}).get("abstractGameState"),
        "inning": ls.get("currentInning"), "half": ls.get("inningHalf"), "outs": ls.get("outs"),
        "batter": (matchup.get("batter") or {}).get("fullName"),
        "pitcher": pitcher,
        "pitcher_pitch_count": pitcher_pitches,
        "player_stats": stats,
    }


def fetch_live_feed(game_pk):
    r = requests.get(LIVE_FEED_URL.format(game_pk=game_pk), timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/data/test_mlb.py -q` — ALL PASS.

```bash
git add edge/data/mlb.py tests/data/test_mlb.py
git commit -m "feat(live): GUMBO live-feed parser — situation, matchup, per-player pace"
```

---

### Task 3: Alert lifecycle (pure) — `edge/livefeed.py`

**Files:**
- Create: `edge/livefeed.py` (NOT `edge/live.py` — that module exists and holds the projector)
- Test: `tests/test_livefeed.py`

**Interfaces:**
- Consumes: EV rows as produced by `edge.ev.ev_rows` (`{player, prop_type, line, side, dfs_breakeven, consensus_p, market_edge, books, line_match, ...}`); live state from Task 2.
- Produces: `LIVE_HIGHLIGHT = 0.04`; `alert_key(row) -> str` (`player|prop|line|side` lowered); `update_alerts(open_alerts: dict, rows: list, now: str) -> (open_alerts, opened, closed)` — opens on `line_match and market_edge >= LIVE_HIGHLIGHT`, updates prices in place, closes (stamped `closed_at`) anything no longer qualifying; `context_line(row, live_state) -> str | None` — e.g. `"Ks 7 · 82 pitches · Bot 6, 2 out"` for a Strikeouts prop, `"H 2 · TB 5 · Bot 6, 2 out"` for hitter props, None when the player isn't in any live boxscore.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_livefeed.py`:

```python
from edge.livefeed import LIVE_HIGHLIGHT, alert_key, update_alerts, context_line


def _row(edge=0.05, player="Kevin Gausman", prop="Strikeouts", line=7.5, side="over"):
    return {"player": player, "prop_type": prop, "line": line, "side": side,
            "dfs_platform": "Underdog", "dfs_breakeven": 0.5345,
            "consensus_p": 0.5345 + edge, "market_edge": edge,
            "books": ["pinnacle"], "line_match": True, "book_line": line}


def test_opens_at_threshold_updates_and_closes():
    alerts, opened, closed = update_alerts({}, [_row(0.05)], "t1")
    assert len(opened) == 1 and closed == []
    k = alert_key(_row())
    assert alerts[k]["opened_at"] == "t1" and alerts[k]["market_edge"] == 0.05

    alerts, opened, closed = update_alerts(alerts, [_row(0.06)], "t2")
    assert opened == [] and closed == []
    assert alerts[k]["market_edge"] == 0.06          # updated in place
    assert alerts[k]["opened_at"] == "t1"            # opening time preserved

    alerts, opened, closed = update_alerts(alerts, [_row(0.01)], "t3")
    assert alerts == {} and len(closed) == 1
    assert closed[0]["closed_at"] == "t3"


def test_below_threshold_never_opens():
    alerts, opened, _ = update_alerts({}, [_row(LIVE_HIGHLIGHT - 0.001)], "t1")
    assert alerts == {} and opened == []


def test_disappeared_row_closes():
    alerts, _, _ = update_alerts({}, [_row(0.05)], "t1")
    alerts, _, closed = update_alerts(alerts, [], "t2")
    assert alerts == {} and len(closed) == 1


LIVE_STATE = {"inning": 6, "half": "Bottom", "outs": 2,
              "player_stats": {"kevin gausman": {"strikeOuts": 7, "hits": 0, "totalBases": 0,
                                                 "numberOfPitches": 82}}}


def test_context_line_pitcher_and_missing_player():
    assert context_line(_row(), LIVE_STATE) == "Ks 7 · 82 pitches · Bot 6, 2 out"
    assert context_line(_row(player="Nobody"), LIVE_STATE) is None
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_livefeed.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/livefeed.py`**

```python
"""Live-alert lifecycle (pure). An alert opens when a live UD line's market edge
clears LIVE_HIGHLIGHT with an exact line match, updates in place while it lasts,
and closes the moment it stops qualifying — expired alerts are archive material,
never display material. Fatter live holds justify the higher bar vs pregame."""

LIVE_HIGHLIGHT = 0.04   # +4.0 pts; pregame's bar is +3.0 (edge/ev.py HIGHLIGHT_EDGE)


def alert_key(row):
    return "|".join([str(row["player"]).lower().strip(), str(row["prop_type"]).lower().strip(),
                     str(row["line"]), str(row["side"])])


def update_alerts(open_alerts, rows, now):
    """(current open alerts keyed by alert_key, this tick's ev rows, timestamp) ->
    (next open alerts, newly opened list, newly closed list)."""
    qualifying = {alert_key(r): r for r in rows
                  if r.get("line_match") and (r.get("market_edge") or 0) >= LIVE_HIGHLIGHT}
    nxt, opened, closed = {}, [], []
    for k, r in qualifying.items():
        if k in open_alerts:
            keep = dict(open_alerts[k])
            keep.update(r)                       # refresh prices/edge
            nxt[k] = keep
        else:
            fresh = dict(r)
            fresh["opened_at"] = now
            nxt[k] = fresh
            opened.append(fresh)
    for k, a in open_alerts.items():
        if k not in qualifying:
            dead = dict(a)
            dead["closed_at"] = now
            closed.append(dead)
    return nxt, opened, closed


_SITCH = {"Top": "Top", "Bottom": "Bot"}


def context_line(row, live_state):
    """One glanceable line of game context for an alert, or None if the player
    isn't in any live boxscore yet."""
    stats = (live_state.get("player_stats") or {}).get(str(row["player"]).lower().strip())
    if not stats:
        return None
    if row["prop_type"] == "Strikeouts":
        bits = [f"Ks {stats.get('strikeOuts', 0)}"]
        if stats.get("numberOfPitches") is not None:
            bits.append(f"{stats['numberOfPitches']} pitches")
    else:
        bits = [f"H {stats.get('hits', 0)}", f"TB {stats.get('totalBases', 0)}"]
    half = _SITCH.get(str(live_state.get("half")), str(live_state.get("half") or ""))
    if live_state.get("inning") is not None:
        bits.append(f"{half} {live_state['inning']}, {live_state.get('outs', 0)} out")
    return " · ".join(bits)
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_livefeed.py -q` — ALL PASS.

```bash
git add edge/livefeed.py tests/test_livefeed.py
git commit -m "feat(live): pure alert lifecycle + game-context lines"
```

---

### Task 4: SQLite archive — `edge/livestore.py`

**Files:**
- Create: `edge/livestore.py`
- Modify: `.gitignore` (add `live_board.json` and `live/`)
- Test: `tests/test_livestore.py`

**Interfaces:**
- Produces: `open_store(path) -> sqlite3.Connection` (creates schema, WAL mode); `log_snapshot(conn, ts, kind, payload_dict)`; `log_alert_open(conn, alert)`; `log_alert_close(conn, alert)`; `night_summary(conn) -> {"snapshots": int, "alerts_opened": int, "alerts_closed": int}`. Schema: `snapshots(ts TEXT, kind TEXT, payload TEXT)` and `alerts(akey TEXT, opened_at TEXT, closed_at TEXT, player TEXT, prop_type TEXT, line REAL, side TEXT, consensus_p REAL, breakeven REAL, edge REAL, context TEXT)`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_livestore.py`:

```python
import json

from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary


def _alert(**kw):
    a = {"player": "Kevin Gausman", "prop_type": "Strikeouts", "line": 7.5, "side": "over",
         "consensus_p": 0.58, "dfs_breakeven": 0.5345, "market_edge": 0.046,
         "opened_at": "t1", "context": "Ks 7"}
    a.update(kw)
    return a


def test_snapshots_and_alerts_round_trip():
    conn = open_store(":memory:")
    log_snapshot(conn, "t1", "ud_live", {"props": 3})
    log_alert_open(conn, _alert())
    log_alert_close(conn, _alert(closed_at="t2"))
    s = night_summary(conn)
    assert s == {"snapshots": 1, "alerts_opened": 1, "alerts_closed": 1}
    row = conn.execute("SELECT kind, payload FROM snapshots").fetchone()
    assert row[0] == "ud_live" and json.loads(row[1]) == {"props": 3}
    closed = conn.execute("SELECT closed_at FROM alerts WHERE closed_at IS NOT NULL").fetchone()
    assert closed[0] == "t2"
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_livestore.py -q` — FAIL (module missing).

- [ ] **Step 3: Implement `edge/livestore.py`**

```python
"""Append-only SQLite archive for live nights — the evaluation record. Every poll
snapshot and every alert open/close lands here, so live-feed CLV and alert hit
rates are computable later for every alert ever shown, bet or not."""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS snapshots (ts TEXT, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS alerts (
  akey TEXT, opened_at TEXT, closed_at TEXT,
  player TEXT, prop_type TEXT, line REAL, side TEXT,
  consensus_p REAL, breakeven REAL, edge REAL, context TEXT
);
"""


def open_store(path):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def log_snapshot(conn, ts, kind, payload_dict):
    conn.execute("INSERT INTO snapshots VALUES (?, ?, ?)", (ts, kind, json.dumps(payload_dict)))
    conn.commit()


def _alert_row(a, closed_at=None):
    key = f"{str(a['player']).lower()}|{str(a['prop_type']).lower()}|{a['line']}|{a['side']}"
    return (key, a.get("opened_at"), closed_at, a["player"], a["prop_type"], a["line"], a["side"],
            a.get("consensus_p"), a.get("dfs_breakeven"), a.get("market_edge"), a.get("context"))


def log_alert_open(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", _alert_row(alert))
    conn.commit()


def log_alert_close(conn, alert):
    conn.execute("INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 _alert_row(alert, closed_at=alert.get("closed_at")))
    conn.commit()


def night_summary(conn):
    q = lambda sql: conn.execute(sql).fetchone()[0]
    return {"snapshots": q("SELECT COUNT(*) FROM snapshots"),
            "alerts_opened": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NULL"),
            "alerts_closed": q("SELECT COUNT(*) FROM alerts WHERE closed_at IS NOT NULL")}
```

Append to `.gitignore`:

```
live_board.json
live/
```

- [ ] **Step 4: Run + commit**

Run: `python -m pytest tests/test_livestore.py -q` — ALL PASS.

```bash
git add edge/livestore.py tests/test_livestore.py .gitignore
git commit -m "feat(live): append-only SQLite night archive"
```

---

### Task 5: The engine — `edge/live_run_cli.py`; open PR-1

**Files:**
- Create: `edge/live_run_cli.py`
- Test: none new (network/loop shell; all logic is Tasks 1–4 + reused `edge/ev.py`)

**Interfaces:**
- Consumes: `fetch_live_board` (Task 1), `fetch_live_feed`/`parse_live_state`/`fetch_schedule`/`find_game_pk` (mlb.py), `consensus`/`ev_rows` (edge/ev.py), `update_alerts`/`context_line` (Task 3), `livestore` (Task 4), book fetchers (dk/pinnacle/fanduel), `zoneinfo` ET dates.
- Produces: `live_board.json` at repo root every tick: `{generated_at, tick_seconds, sources: {...ok/error...}, games: [live_state...], alerts: [open alerts w/ context], closed_recent: [last 10 closed], summary: night_summary}`.

- [ ] **Step 1: Implement `edge/live_run_cli.py`**

```python
"""Feed 3 (Live EV) engine — runs on YOUR machine on game nights. Ctrl+C to stop.

Run:  python -m edge.live_run_cli

Every ~12s: pull Underdog's LIVE lines + the book scrapers, devig to consensus
(edge/ev.py, verbatim), open/refresh/expire alerts at +4.0 pts, attach GUMBO game
context, write live_board.json (read by the locally-running dashboard) and the
append-only live/YYYY-MM-DD.db archive. Books are polled every other tick — their
lines move slower than UD's and it halves the request volume. Everything is
fail-soft: a dead source is a red chip in the board, never a crash."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from edge.data.underdog import fetch_live_board
from edge.data.dk import fetch_dk_props
from edge.data.pinnacle import fetch_pinnacle_props
from edge.data.fanduel import fetch_fd_props
from edge.data.mlb import fetch_schedule, fetch_live_feed, parse_live_state
from edge.ev import consensus, ev_rows   # Feed 2's devig engine, reused verbatim
from edge.livefeed import update_alerts, context_line
from edge.livestore import open_store, log_snapshot, log_alert_open, log_alert_close, night_summary
from edge.sources import dedupe_props

TICK_SECONDS = 12


def _now():
    return datetime.now(timezone.utc).isoformat()


def _et_today():
    return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


def _pull(name, fn, health):
    try:
        out = fn()
        health[name] = {"ok": True, "at": _now()}
        return out
    except Exception as e:
        health[name] = {"ok": False, "error": str(e)[:200], "at": _now()}
        return []


def _live_game_pks(schedule):
    pks = []
    for date in schedule.get("dates", []):
        for g in date.get("games", []):
            if (g.get("status") or {}).get("abstractGameState") == "Live":
                pks.append(g.get("gamePk"))
    return pks


def main():
    today = _et_today()
    Path("live").mkdir(exist_ok=True)
    conn = open_store(f"live/{today}.db")
    alerts, tick, book_rows = {}, 0, []
    print(f"live engine up — {today}, tick {TICK_SECONDS}s. Ctrl+C to stop.")
    try:
        while True:
            t0 = time.monotonic()
            health = {}
            ud_live = _pull("underdog_live", fetch_live_board, health)
            if tick % 2 == 0:   # books every other tick — they move slower than UD
                rows = []
                rows += _pull("dk", fetch_dk_props, health)
                rows += _pull("pinnacle", fetch_pinnacle_props, health)
                rows += _pull("fanduel", fetch_fd_props, health)
                if rows:
                    book_rows = rows
            games = []
            try:
                for pk in _live_game_pks(fetch_schedule(today)):
                    games.append(parse_live_state(fetch_live_feed(pk)))
                health["gumbo"] = {"ok": True, "at": _now()}
            except Exception as e:
                health["gumbo"] = {"ok": False, "error": str(e)[:200], "at": _now()}

            market = consensus(book_rows)
            rows, _unmatched = ev_rows(dedupe_props(ud_live), market)
            merged_state = {"player_stats": {}}
            for g in games:
                merged_state["player_stats"].update(g.get("player_stats", {}))
                merged_state.update({k: g.get(k) for k in ("inning", "half", "outs")})
            alerts, opened, closed = update_alerts(alerts, rows, _now())
            for a in alerts.values():
                a["context"] = context_line(a, merged_state)
            for a in opened:
                log_alert_open(conn, a)
                print(f"ALERT  {a['player']} {a['prop_type']} {a['side']} {a['line']} "
                      f"+{a['market_edge'] * 100:.1f} pts  {a.get('context') or ''}")
            for a in closed:
                log_alert_close(conn, a)
            log_snapshot(conn, _now(), "tick",
                         {"ud_live": len(ud_live), "book_rows": len(book_rows),
                          "alerts": len(alerts), "games": len(games)})

            board = {"generated_at": _now(), "tick_seconds": TICK_SECONDS, "sources": health,
                     "games": games, "alerts": sorted(alerts.values(),
                                                      key=lambda a: a["opened_at"], reverse=True),
                     "closed_recent": closed[-10:], "summary": night_summary(conn)}
            Path("live_board.json").write_text(json.dumps(board), encoding="utf-8")

            tick += 1
            time.sleep(max(1.0, TICK_SECONDS - (time.monotonic() - t0)))
    except KeyboardInterrupt:
        print("\nstopped.", night_summary(conn))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Dry smoke (works even with zero live games — daytime OK)**

Run: `python -m edge.live_run_cli` for ~30 seconds, then Ctrl+C.
Expected: tick lines write `live_board.json` (check it exists and parses: `python -c "import json; print(json.load(open('live_board.json'))['summary'])"`), `live/<today>.db` exists, no crash with zero live games / dead books. Run `python -m pytest tests/ -q` — clean. Delete the local artifacts (`rm live_board.json; rm -rf live/`) — they're gitignored but keep the tree tidy.

- [ ] **Step 3: Commit + open PR-1**

```bash
git add edge/live_run_cli.py
git commit -m "feat(live): game-night engine — 12s tick, alerts, GUMBO context, night archive"
git push -u origin feat/live-engine
gh pr create --title "feat: Live EV engine (Feed 3, local game-night robot)" --body "Program §C per docs/superpowers/specs/2026-07-06-the-edge-three-feed-program-design.md: UD live lines + book consensus through the Feed-2 devig engine, +4.0pt alert lifecycle, GUMBO context, SQLite night archives, live_board.json for the local dashboard. UD live-flag key to be confirmed in the first live window (predicate is tolerant until then)."
```

After review: `gh pr merge --merge`.

---

### Task 6: `/api/live` + `LiveBoard` component (PR-2)

**Files:**
- Create: `dashboard/app/api/live/route.ts`
- Create: `dashboard/components/LiveBoard.tsx`
- Modify: `dashboard/components/DashboardShell.tsx` (swap `LiveOffline` → `LiveBoard`)
- Test: `dashboard/__tests__/liveBoard.test.ts`

**Interfaces:**
- Produces: `GET /api/live` → `{ board: LiveBoardData | null }` (null when `../live_board.json` doesn't exist or is stale >60s — the deployed site and idle local site both show offline); `lib` logic stays inside the route + a pure `isFresh(generatedAt: string, now: string): boolean` exported from `dashboard/lib/liveBoard.ts` for testability; `LiveBoard` renders offline state itself (keep `LiveOffline` as its empty state — import and reuse, don't delete).

- [ ] **Step 1: Branch + failing test**

```bash
git checkout main
git pull
git checkout -b feat/live-board
```

Create `dashboard/lib/liveBoard.ts` types + freshness first, test-driven. Test `dashboard/__tests__/liveBoard.test.ts`:

```ts
import { describe, it, expect } from "vitest";
import { isFresh } from "@/lib/liveBoard";

describe("live board freshness", () => {
  it("fresh within 60s, stale after", () => {
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:00:45Z")).toBe(true);
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:01:30Z")).toBe(false);
    expect(isFresh("junk", "2026-07-08T22:00:00Z")).toBe(false);
  });
});
```

Run: `cd dashboard` then `npx vitest run __tests__/liveBoard.test.ts` — FAIL (module missing).

- [ ] **Step 2: Implement `dashboard/lib/liveBoard.ts`**

```ts
// Feed 3's local board. The engine rewrites live_board.json every ~12s; anything
// older than 60s means the engine stopped — show offline, not zombie data.
export interface LiveAlert {
  player: string; prop_type: string; line: number; side: string;
  consensus_p: number | null; dfs_breakeven: number | null; market_edge: number | null;
  books: string[]; opened_at: string; closed_at?: string; context?: string | null;
}
export interface LiveGame {
  game_pk: number | null; inning: number | null; half: string | null; outs: number | null;
  batter: string | null; pitcher: string | null; pitcher_pitch_count: number | null;
}
export interface LiveBoardData {
  generated_at: string; tick_seconds: number;
  sources: Record<string, { ok: boolean; error?: string; at: string }>;
  games: LiveGame[]; alerts: LiveAlert[]; closed_recent: LiveAlert[];
  summary: { snapshots: number; alerts_opened: number; alerts_closed: number };
}

export function isFresh(generatedAt: string, now: string, maxMs = 60_000): boolean {
  const age = new Date(now).getTime() - new Date(generatedAt).getTime();
  return !Number.isNaN(age) && age >= 0 && age <= maxMs;
}
```

Run: `npx vitest run __tests__/liveBoard.test.ts` — ALL PASS.

- [ ] **Step 3: Implement `dashboard/app/api/live/route.ts`**

```ts
import { NextResponse } from "next/server";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { isFresh, type LiveBoardData } from "@/lib/liveBoard";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// The engine writes live_board.json at the REPO root; next dev/start runs in
// dashboard/. On Vercel the file never exists -> permanent offline state.
const BOARD_PATH = path.resolve(process.cwd(), "..", "live_board.json");

export async function GET() {
  try {
    const raw = await readFile(BOARD_PATH, "utf-8");
    const board = JSON.parse(raw) as LiveBoardData;
    if (!isFresh(board.generated_at, new Date().toISOString())) {
      return NextResponse.json({ board: null, reason: "stale" });
    }
    return NextResponse.json({ board });
  } catch {
    return NextResponse.json({ board: null });
  }
}
```

- [ ] **Step 4: Implement `dashboard/components/LiveBoard.tsx`**

```tsx
"use client";
import { useEffect, useRef, useState } from "react";
import type { LiveBoardData, LiveAlert } from "@/lib/liveBoard";
import { fmtPct } from "@/lib/format";
import { LiveOffline } from "./LiveOffline";

const akey = (a: LiveAlert) => `${a.player}|${a.prop_type}|${a.line}|${a.side}`;

export function LiveBoard() {
  const [board, setBoard] = useState<LiveBoardData | null>(null);
  const [notify, setNotify] = useState(false);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const j = await (await fetch("/api/live", { cache: "no-store" })).json();
        if (!stop) setBoard(j.board ?? null);
      } catch { if (!stop) setBoard(null); }
    };
    void poll();
    const t = setInterval(poll, 5_000);
    return () => { stop = true; clearInterval(t); };
  }, []);

  useEffect(() => {
    if (!board || !notify || typeof Notification === "undefined") return;
    for (const a of board.alerts) {
      const k = akey(a);
      if (!seen.current.has(k)) {
        seen.current.add(k);
        if (Notification.permission === "granted") {
          new Notification(`Live EV: ${a.player} ${a.prop_type} ${a.side} ${a.line}`,
            { body: `+${((a.market_edge ?? 0) * 100).toFixed(1)} pts · ${a.context ?? ""}` });
        }
      }
    }
  }, [board, notify]);

  if (!board) return <LiveOffline />;

  const ageS = Math.round((Date.now() - new Date(board.generated_at).getTime()) / 1000);
  return (
    <div className="mt-4 space-y-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs uppercase tracking-wider text-amber-400">Live · tick {board.tick_seconds}s · {ageS}s ago</span>
        <span className="flex items-center gap-3 text-xs">
          {Object.entries(board.sources).map(([n, s]) => (
            <span key={n} className={s.ok ? "text-emerald-400" : "text-red-400"}>{n} {s.ok ? "✓" : "✗"}</span>
          ))}
          <label className="flex items-center gap-1 text-faint">
            <input type="checkbox" checked={notify}
              onChange={(e) => { setNotify(e.target.checked); if (e.target.checked && typeof Notification !== "undefined") void Notification.requestPermission(); }} />
            notify
          </label>
        </span>
      </div>

      <div className="rounded-lg border border-line bg-panel p-3">
        <div className="mb-2 text-[10px] uppercase tracking-wider text-faint">Alerts ({board.alerts.length})</div>
        {board.alerts.length === 0 && <div className="py-3 text-faint">No live edges ≥ +4.0 pts right now.</div>}
        {board.alerts.map((a) => (
          <div key={akey(a)} className="flex items-center justify-between border-b border-line/50 py-1.5 last:border-0">
            <span>
              <span className="font-medium text-zinc-100">{a.player}</span> {a.prop_type} {a.side} {a.line}
              {a.context && <span className="ml-2 text-faint">{a.context}</span>}
            </span>
            <span className="font-mono">
              <span className="mr-3 text-muted">{fmtPct(a.consensus_p)} vs {fmtPct(a.dfs_breakeven)}</span>
              <span className="font-medium text-amber-400">+{((a.market_edge ?? 0) * 100).toFixed(1)}</span>
              <span className="ml-2 text-[10px] text-faint">{a.books.join("+")}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {board.games.map((g) => (
          <div key={String(g.game_pk)} className="rounded-lg border border-line bg-panel p-3 text-xs">
            <div className="text-faint">{g.half} {g.inning} · {g.outs} out</div>
            <div className="mt-1 text-zinc-200">{g.pitcher ?? "—"} <span className="text-faint">P{g.pitcher_pitch_count ?? "—"}</span></div>
            <div className="text-muted">vs {g.batter ?? "—"}</div>
          </div>
        ))}
      </div>

      {board.closed_recent.length > 0 && (
        <details className="text-xs text-faint">
          <summary>recently expired ({board.closed_recent.length})</summary>
          {board.closed_recent.map((a, i) => (
            <div key={i} className="py-0.5">{a.player} {a.prop_type} {a.side} {a.line} — edge closed</div>
          ))}
        </details>
      )}
      <div className="text-[10px] text-faint">
        Night: {board.summary.alerts_opened + board.summary.alerts_closed} alerts · {board.summary.snapshots} snapshots archived ·
        execution is manual — log taken bets in the Ledger with feed <span className="text-amber-400">live-ev</span>.
      </div>
    </div>
  );
}
```

- [ ] **Step 5: Swap into the shell**

In `dashboard/components/DashboardShell.tsx`: replace the `LiveOffline` import with `import { LiveBoard } from "./LiveBoard";` and the branch `{nav.feed === "live" && <LiveOffline />}` with `{nav.feed === "live" && <LiveBoard />}`. (`LiveOffline` stays — `LiveBoard` uses it as its empty state.)

- [ ] **Step 6: Full check + commit**

Run: `cd dashboard` then `npx vitest run`, `npx tsc --noEmit`, `npx next build` — all clean.

```bash
git add dashboard/lib/liveBoard.ts dashboard/app/api/live/route.ts dashboard/components/LiveBoard.tsx dashboard/components/DashboardShell.tsx dashboard/__tests__/liveBoard.test.ts
git commit -m "feat(live): /api/live + LiveBoard workspace (offline-aware, notifications)"
```

---

### Task 7: BetForm feed selector + runbook; open PR-2

**Files:**
- Modify: `dashboard/components/BetForm.tsx`
- Modify: `docs/the-edge-runbook.md`

The runbook's logging flow ("log it in the Ledger with feed live-ev") requires the manual BetForm to be able to SET a feed — today it posts without one and everything defaults to `reasoning`.

- [ ] **Step 1: Add a feed selector to `dashboard/components/BetForm.tsx`**

Read the file first, then three surgical additions matching its existing style:

1. Import the type: `import type { FeedTag } from "@/lib/betTypes";` (extend the existing betTypes import if one exists).
2. State beside the existing platform/play-type state: `const [feed, setFeed] = useState<FeedTag>("reasoning");`
3. A select rendered next to the platform selector (reuse the form's existing select styling classes verbatim):

```tsx
        <select value={feed} onChange={(e) => setFeed(e.target.value as FeedTag)}>
          <option value="reasoning">reasoning</option>
          <option value="market-ev">market-ev</option>
          <option value="live-ev">live-ev</option>
        </select>
```

4. Include `feed,` in the JSON object the form's save handler POSTs to `/api/bets` (the body already carries platform/play_type/stake/legs — add the key beside them). `buildSlipFromInput` already validates it (unknown → `reasoning`), so no server change.

Verify: `cd dashboard` then `npx vitest run` and `npx tsc --noEmit` — clean. Manual: `npx next dev` → Ledger workspace → BetForm shows the feed select defaulting to `reasoning`.

```bash
git add dashboard/components/BetForm.tsx
git commit -m "feat(live): feed selector on the manual BetForm (live-ev logging path)"
```

- [ ] **Step 2: Add the game-night section to the runbook** (after the nightly-loop section)

```markdown
## Live nights (Feed 3)

1. Start the engine at first pitch: `python -m edge.live_run_cli` (repo root; Ctrl+C to stop).
2. Open the dashboard locally beside it (`cd dashboard && npm run dev`) → **Live** workspace.
   The deployed site always shows "engine offline" — live is local-only by design.
3. Alerts open at **+4.0 pts** vs the sharp-book consensus and expire the moment the edge
   closes. The context line (Ks/pitches/inning) is GUMBO game state, not a verdict.
4. Execution is your thumb in the Underdog app. Log anything you take in the **Ledger**
   with feed **live-ev** (2+ legs, same platform) so live P/L reports separately.
5. Every alert and snapshot lands in `live/YYYY-MM-DD.db` — the night is evaluable later
   whether or not you bet. No conclusions before 50 settled live-ev slips.
```

- [ ] **Step 3: Commit + PR**

```bash
git add docs/the-edge-runbook.md
git commit -m "docs(live): game-night runbook"
git push -u origin feat/live-board
gh pr create --title "feat: Live workspace — alerts board + game panels (local engine)" --body "/api/live reads the engine's live_board.json (60s freshness gate; deployed site stays offline-state). LiveBoard: alerts with GUMBO context + notifications, game panels, night summary. Runbook game-night section."
```

After review: `gh pr merge --merge`.

---

### Task 8: Verification + first live window (manual)

- [ ] **Step 1: Green sweep on `main`** — `python -m pytest tests/ -q`; `cd dashboard`: `npx vitest run`, `npx tsc --noEmit`, `npx next build`.
- [ ] **Step 2: MANUAL — deploy** (Live workspace's offline state must ship): `cd dashboard && npx vercel --prod --yes` with explicit OK. Smoke: deployed Live workspace shows the offline card.
- [ ] **Step 3: MANUAL — first live window (an evening with MLB games in progress):**
  - Start engine + local dashboard. Confirm: UD live source chip green and `ud_live > 0` in the tick snapshots **← this confirms the live-flag key**; if `ud_live` stays 0 while games are live, dump one payload (`python -c "import requests,json; ..."` per Task 1's predicate) and narrow `_is_live` to the real key, updating the fixture — that's the expected empirical step, done once.
  - Watch one alert open and expire; confirm it's in `live/<date>.db` (`python -c "from edge.livestore import open_store, night_summary; print(night_summary(open_store('live/<date>.db')))"`).
  - If you take one: log it (feed `live-ev`) and confirm the Ledger filter isolates it.
- [ ] **Step 4:** Record in the PR comment: the confirmed UD live-flag key, which books were alive during the window, and the night summary.

---

### Out of scope (per spec §C)

NBA source modules (October — engine is sport-parameterized already via the fetchers). Sound alerts. Auto-refresh of book weights. Multi-outcome live Kelly. Anything that places a bet. Cloud/Blob writes on the fast clock.

---
