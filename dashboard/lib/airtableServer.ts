import "server-only";
import type { Slip, SlipResult, Leg, FeedTag } from "./betTypes";

type Fields = Record<string, unknown>;
interface Rec { id: string; fields: Fields; }
interface Env { AIRTABLE_API_KEY: string; AIRTABLE_BASE_ID: string; AIRTABLE_BETS_TABLE_ID: string; }
interface Opts { fetchImpl?: typeof fetch; env?: Env; }

function cfg(env?: Env): Env {
  const e = env ?? {
    AIRTABLE_API_KEY: process.env.AIRTABLE_API_KEY!,
    AIRTABLE_BASE_ID: process.env.AIRTABLE_BASE_ID!,
    AIRTABLE_BETS_TABLE_ID: process.env.AIRTABLE_BETS_TABLE_ID!,
  };
  if (!e.AIRTABLE_API_KEY || !e.AIRTABLE_BASE_ID || !e.AIRTABLE_BETS_TABLE_ID) {
    throw new Error("airtable env not configured");
  }
  return e;
}
const baseUrl = (e: Env) => `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${e.AIRTABLE_BETS_TABLE_ID}`;
const headers = (e: Env) => ({ Authorization: `Bearer ${e.AIRTABLE_API_KEY}`, "Content-Type": "application/json" });

export function slipToFields(s: Slip): Fields {
  return {
    Date: s.date, Platform: s.platform, "Play Type": s.play_type, Size: s.size,
    Legs: JSON.stringify(s.legs), Stake: s.stake, Multiplier: s.multiplier,
    "Potential Payout": s.potential_payout, Result: s.result,
    Hits: s.hits, "Actual P/L": s.actual_pl, "Settled By": s.settled_by,
    Feed: s.feed,
    Notes: s.notes ?? "",
  };
}

export function fieldsToSlip(rec: Rec): Slip {
  const f = rec.fields;
  const legs = typeof f.Legs === "string" && f.Legs ? (JSON.parse(f.Legs) as Leg[]) : [];
  return {
    id: rec.id,
    date: String(f.Date ?? ""),
    platform: f.Platform as Slip["platform"],
    play_type: (f["Play Type"] as Slip["play_type"]) ?? "Power",
    size: Number(f.Size ?? legs.length),
    legs,
    stake: Number(f.Stake ?? 0),
    multiplier: Number(f.Multiplier ?? 0),
    potential_payout: Number(f["Potential Payout"] ?? 0),
    result: (f.Result as SlipResult) ?? "Pending",
    hits: f.Hits === undefined || f.Hits === null ? null : Number(f.Hits),
    actual_pl: Number(f["Actual P/L"] ?? 0),
    settled_by: (f["Settled By"] as Slip["settled_by"]) ?? null,
    feed: (f["Feed"] === "market-ev" || f["Feed"] === "live-ev") ? f["Feed"] as FeedTag : "reasoning",
    notes: String(f.Notes ?? ""),
  };
}

async function call(url: string, init: RequestInit, e: Env, fetchImpl: typeof fetch) {
  const res = await fetchImpl(url, { ...init, headers: { ...headers(e), ...(init.headers ?? {}) } });
  if (!res.ok) throw new Error(`airtable ${res.status}: ${JSON.stringify(await res.json().catch(() => ({})))}`);
  return res.json();
}

export async function createBet(s: Slip, o: Opts = {}): Promise<Slip> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const rec = await call(baseUrl(e), { method: "POST", body: JSON.stringify({ fields: slipToFields(s), typecast: true }) }, e, fetchImpl);
  return fieldsToSlip(rec as Rec);
}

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

export async function updateBet(
  id: string, patch: Partial<Pick<Slip, "result" | "hits" | "actual_pl" | "settled_by" | "notes">>, o: Opts = {},
): Promise<Slip> {
  const e = cfg(o.env); const fetchImpl = o.fetchImpl ?? fetch;
  const fields: Fields = {};
  if (patch.result !== undefined) fields["Result"] = patch.result;
  if (patch.hits !== undefined) fields["Hits"] = patch.hits;
  if (patch.actual_pl !== undefined) fields["Actual P/L"] = patch.actual_pl;
  if (patch.settled_by !== undefined) fields["Settled By"] = patch.settled_by;
  if (patch.notes !== undefined) fields["Notes"] = patch.notes;
  const rec = await call(`${baseUrl(e)}/${id}`, { method: "PATCH", body: JSON.stringify({ fields, typecast: true }) }, e, fetchImpl);
  return fieldsToSlip(rec as Rec);
}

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

export function fieldsToPick(rec: { fields: Record<string, unknown> }): SkillPick {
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
    bet_status: f["Bet Status"] != null ? String(f["Bet Status"]) : null,
    closing_line: f["Closing Line"] === undefined || f["Closing Line"] === null ? null : Number(f["Closing Line"]),
    clv: f["CLV"] === undefined || f["CLV"] === null ? null : Number(f["CLV"]),
    edge_type: f["Edge Type"] != null ? String(f["Edge Type"]) : null,
    key_factors: Array.isArray(f["Key Factors"]) ? (f["Key Factors"] as unknown[]).map(String) : [],
    blind_projection: numOrNull(f["Blind Projection"]),
    model_p_over: numOrNull(f["Model P(over)"]),
    baseline_lean: f["Baseline Lean"] != null ? String(f["Baseline Lean"]) : null,
    actual_value: numOrNull(f["Actual Value"]),
    model_version: f["Model Version"] != null ? String(f["Model Version"]) : null,
  };
}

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

// --- Freshness anchors for the status bar's robot dots ------------------------
const BETS_TABLE_DEFAULT = "tblNWQpLulcDeT0d6";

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
    ?? process.env.AIRTABLE_BETS_TABLE_ID ?? BETS_TABLE_DEFAULT;
  const betsUrl = `https://api.airtable.com/v0/${e.AIRTABLE_BASE_ID}/${betsTable}`;
  const [clvAt, gradedAt, settledAt] = await Promise.all([
    newestField(picksUrl, e.AIRTABLE_API_KEY, "NOT({Closing Captured At}='')", "Closing Captured At", "Closing Captured At", fetchImpl),
    newestField(picksUrl, e.AIRTABLE_API_KEY, "NOT({Result}='Pending')", "Game Date", "Game Date", fetchImpl),
    newestField(betsUrl, e.AIRTABLE_API_KEY, "NOT({Result}='Pending')", "Date", "Date", fetchImpl),
  ]);
  return { clvAt, gradedAt, settledAt };
}
