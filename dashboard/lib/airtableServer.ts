import "server-only";
// Backend swap (2026-07-16, M3 of the Airtable -> Supabase pick-store migration —
// docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md).
// This file used to speak Airtable's REST API directly. It now reads/writes the same
// data from Supabase-hosted Postgres via PostgREST (plain `fetch`, no @supabase/supabase-js —
// the dashboard has zero HTTP-client deps today, and PostgREST's filter query strings cover
// everything this file needs, so the SDK would only add bundle weight for no behavior gain).
// Filename kept as `airtableServer.ts` (not renamed to e.g. pickStore.ts): 16 files import
// from this path, so a rename would be pure churn for no benefit — minimal-diff wins.
// Every exported function keeps its old name, signature, and SkillPick[]/Slip[] return shape;
// `fieldsToPick`/`fieldsToSlip` now translate flat snake_case Postgres rows (not Airtable's
// {id, fields} envelope) into those same shapes. The "never break the page" degrade contract
// is unchanged: on any failure these functions throw, and every API route under app/api/
// already catches that and degrades to empty data + an `error` string.
import type { Slip, SlipResult, Leg, FeedTag } from "./betTypes";

type Row = Record<string, unknown>;

interface Env { SUPABASE_URL: string; SUPABASE_KEY: string; }
interface Opts { fetchImpl?: typeof fetch; env?: Env; pageSize?: number; }

const DEFAULT_PAGE_SIZE = 1000; // PostgREST's own default cap; loop past it so history never truncates.

function cfg(env?: Env): Env {
  const e = env ?? {
    SUPABASE_URL: process.env.SUPABASE_URL ?? "",
    // Server-only file (see `import "server-only"` above) — this key never reaches the
    // client bundle. Prefer the service-role key (bypasses RLS entirely, so no policies to
    // author/maintain for a single-user app); fall back to an anon key if that's what's set.
    SUPABASE_KEY: process.env.SUPABASE_SERVICE_ROLE_KEY || process.env.SUPABASE_ANON_KEY || "",
  };
  if (!e.SUPABASE_URL || !e.SUPABASE_KEY) {
    throw new Error(
      "supabase env not configured: set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY (or SUPABASE_ANON_KEY) in Vercel",
    );
  }
  return e;
}

const restUrl = (e: Env, table: string) => `${e.SUPABASE_URL.replace(/\/$/, "")}/rest/v1/${table}`;
const headers = (e: Env, extra?: Record<string, string>) => ({
  apikey: e.SUPABASE_KEY,
  Authorization: `Bearer ${e.SUPABASE_KEY}`,
  "Content-Type": "application/json",
  ...(extra ?? {}),
});

async function call(
  url: string, init: RequestInit, e: Env, fetchImpl: typeof fetch, extraHeaders?: Record<string, string>,
): Promise<unknown> {
  const res = await fetchImpl(url, { ...init, headers: { ...headers(e, extraHeaders), ...(init.headers ?? {}) } });
  if (!res.ok) throw new Error(`supabase ${res.status}: ${JSON.stringify(await res.json().catch(() => ({})))}`);
  return res.json();
}

/** Page through a PostgREST list endpoint with `limit`/`offset` so a table that outgrows
 * the default page size never silently truncates (mirrors the old Airtable offset-cursor
 * loop, just against Postgres's pagination model instead of Airtable's opaque cursor). */
async function paginatedGet(baseUrl: string, e: Env, fetchImpl: typeof fetch, pageSize = DEFAULT_PAGE_SIZE): Promise<Row[]> {
  const out: Row[] = [];
  let offset = 0;
  const sep = baseUrl.includes("?") ? "&" : "?";
  for (;;) {
    const url = `${baseUrl}${sep}limit=${pageSize}&offset=${offset}`;
    const page = await call(url, { method: "GET" }, e, fetchImpl) as Row[];
    out.push(...page);
    if (page.length < pageSize) break;
    offset += pageSize;
  }
  return out;
}

// --- Bets table ----------------------------------------------------------------

export function slipToFields(s: Slip): Row {
  return {
    date: s.date, platform: s.platform, play_type: s.play_type, size: s.size,
    legs: s.legs, stake: s.stake, multiplier: s.multiplier,
    potential_payout: s.potential_payout, result: s.result,
    hits: s.hits, actual_pl: s.actual_pl, settled_by: s.settled_by,
    feed: s.feed, notes: s.notes ?? "",
  };
}

export function fieldsToSlip(row: Row): Slip {
  const legs = Array.isArray(row.legs) ? (row.legs as Leg[]) : [];
  return {
    id: row.id != null ? String(row.id) : undefined,
    date: String(row.date ?? ""),
    platform: row.platform as Slip["platform"],
    play_type: (row.play_type as Slip["play_type"]) ?? "Power",
    size: Number(row.size ?? legs.length),
    legs,
    stake: Number(row.stake ?? 0),
    multiplier: Number(row.multiplier ?? 0),
    potential_payout: Number(row.potential_payout ?? 0),
    result: (row.result as SlipResult) ?? "Pending",
    hits: row.hits === undefined || row.hits === null ? null : Number(row.hits),
    actual_pl: Number(row.actual_pl ?? 0),
    settled_by: (row.settled_by as Slip["settled_by"]) ?? null,
    feed: (row.feed === "market-ev" || row.feed === "live-ev") ? row.feed as FeedTag : "reasoning",
    notes: String(row.notes ?? ""),
  };
}

export async function createBet(s: Slip, o: Opts = {}): Promise<Slip> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const rows = await call(
    restUrl(e, "bets"), { method: "POST", body: JSON.stringify(slipToFields(s)) },
    e, fetchImpl, { Prefer: "return=representation" },
  ) as Row[];
  return fieldsToSlip(rows[0]);
}

export async function listBets(o: Opts = {}): Promise<Slip[]> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const rows = await paginatedGet(`${restUrl(e, "bets")}?select=*&order=date.desc`, e, fetchImpl, o.pageSize);
  return rows.map(fieldsToSlip);
}

export async function updateBet(
  id: string, patch: Partial<Pick<Slip, "result" | "hits" | "actual_pl" | "settled_by" | "notes">>, o: Opts = {},
): Promise<Slip> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const fields: Row = {};
  if (patch.result !== undefined) fields.result = patch.result;
  if (patch.hits !== undefined) fields.hits = patch.hits;
  if (patch.actual_pl !== undefined) fields.actual_pl = patch.actual_pl;
  if (patch.settled_by !== undefined) fields.settled_by = patch.settled_by;
  if (patch.notes !== undefined) fields.notes = patch.notes;
  const url = `${restUrl(e, "bets")}?id=eq.${encodeURIComponent(id)}`;
  const rows = await call(
    url, { method: "PATCH", body: JSON.stringify(fields) }, e, fetchImpl, { Prefer: "return=representation" },
  ) as Row[];
  if (!rows.length) throw new Error(`supabase: bet ${id} not found`);
  return fieldsToSlip(rows[0]);
}

// --- Picks table (read-only, for the Slip Builder / Eval / CLV tabs) -----------

export interface SkillPick {
  player: string; prop_type: string; line: number; direction: "over" | "under";
  confidence: number | null; team: string | null; opponent: string | null;
  game_date: string; result: string; bet_status: string | null;
  closing_line: number | null;    // from the nightly CLV job; null until scored
  clv: number | null;             // signed, positive = beat the close; 0 = matched (real data)
  edge_type: string | null;         // skill's primary edge bucket (v3.1+)
  key_factors: string[];            // fixed-vocabulary tags (v3.1+)
  blind_projection: number | null;  // skill's frozen pre-reveal stat estimate
  model_p_over: number | null;      // backfilled: model's P(over) at the close
  baseline_lean: string | null;     // backfilled: model's Over/Under at the close
  actual_value: number | null;      // from grading; 0 is real data
  model_version: string | null;
}

export function normDir(s: string): "over" | "under" {
  return String(s).toLowerCase().startsWith("u") ? "under" : "over";
}

const numOrNull = (v: unknown): number | null => (v === undefined || v === null ? null : Number(v));

/** Maps a flat `picks` row (snake_case Postgres columns, spec section 4) to SkillPick.
 * Column names already match SkillPick's field names 1:1 except `confidence_pct` -> `confidence`. */
export function fieldsToPick(row: Row): SkillPick {
  const conf = row["confidence_pct"];
  return {
    player: String(row["player"] ?? ""),
    prop_type: String(row["prop_type"] ?? ""),
    line: Number(row["line"] ?? 0),
    direction: normDir(String(row["direction"] ?? "over")),
    confidence: conf === undefined || conf === null ? null : Number(conf),
    team: row["team"] != null ? String(row["team"]) : null,
    opponent: row["opponent"] != null ? String(row["opponent"]) : null,
    game_date: String(row["game_date"] ?? ""),
    result: String(row["result"] ?? "Pending"),
    bet_status: row["bet_status"] != null ? String(row["bet_status"]) : null,
    closing_line: numOrNull(row["closing_line"]),
    clv: numOrNull(row["clv"]),
    edge_type: row["edge_type"] != null ? String(row["edge_type"]) : null,
    key_factors: Array.isArray(row["key_factors"]) ? (row["key_factors"] as unknown[]).map(String) : [],
    blind_projection: numOrNull(row["blind_projection"]),
    model_p_over: numOrNull(row["model_p_over"]),
    baseline_lean: row["baseline_lean"] != null ? String(row["baseline_lean"]) : null,
    actual_value: numOrNull(row["actual_value"]),
    model_version: row["model_version"] != null ? String(row["model_version"]) : null,
  };
}

export async function listTodaysPicks(today: string, o: Opts = {}): Promise<SkillPick[]> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const url = `${restUrl(e, "picks")}?select=*&game_date=eq.${encodeURIComponent(today)}`;
  const rows = await paginatedGet(url, e, fetchImpl, o.pageSize);
  return rows.map(fieldsToPick).filter((p) => p.game_date === today); // belt-and-braces
}

/** Picks for an explicit set of ET game dates (the CLV tab's window). Server-side
 * `in.(...)` filter + limit/offset pagination — mirrors listTodaysPicks. */
export async function listPicksForDates(dates: string[], o: Opts = {}): Promise<SkillPick[]> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const inList = dates.map((d) => encodeURIComponent(d)).join(",");
  const url = `${restUrl(e, "picks")}?select=*&game_date=in.(${inList})`;
  const rows = await paginatedGet(url, e, fetchImpl, o.pageSize);
  return rows.map(fieldsToPick);
}

/** Every pick in the table (no filter). The Eval tab needs lifetime history and the
 * table is small (~15 picks/night), so a windowed filter isn't worth its complexity. */
export async function listAllPicks(o: Opts = {}): Promise<SkillPick[]> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const url = `${restUrl(e, "picks")}?select=*&order=game_date.desc`;
  const rows = await paginatedGet(url, e, fetchImpl, o.pageSize);
  return rows.map(fieldsToPick);
}

// --- Freshness anchors for the status bar's robot dots ------------------------

async function newestField(
  e: Env, table: string, filter: string, orderCol: string, field: string, fetchImpl: typeof fetch,
): Promise<string | null> {
  try {
    const url = `${restUrl(e, table)}?select=${encodeURIComponent(field)}&${filter}&order=${orderCol}.desc&limit=1`;
    const rows = await call(url, { method: "GET" }, e, fetchImpl) as Row[];
    const v = rows[0]?.[field];
    return v == null ? null : String(v);
  } catch {
    return null;
  }
}

/** Freshness anchors for the status bar's nightly-robot dots. Each is one
 * limit=1 query; every failure degrades to null ("unknown"), never throws. */
export async function healthTimestamps(
  o: Opts = {},
): Promise<{ clvAt: string | null; gradedAt: string | null; settledAt: string | null }> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const [clvAt, gradedAt, settledAt] = await Promise.all([
    newestField(e, "picks", "closing_captured_at=not.is.null", "closing_captured_at", "closing_captured_at", fetchImpl),
    newestField(e, "picks", "result=neq.Pending", "game_date", "game_date", fetchImpl),
    newestField(e, "bets", "result=neq.Pending", "date", "date", fetchImpl),
  ]);
  return { clvAt, gradedAt, settledAt };
}
