import { describe, it, expect, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { normDir, fieldsToPick, listTodaysPicks, listPicksForDates, listAllPicks, healthTimestamps } from "@/lib/airtableServer";

const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "appX", AIRTABLE_PICKS_TABLE_ID: "tblP" };
const env2 = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "b", AIRTABLE_PICKS_TABLE_ID: "tp", AIRTABLE_BETS_TABLE_ID: "tb" };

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
      "Game Date": "2026-06-26", Result: "Pending", "Bet Status": "BET" } });
    expect(p).toEqual({ player: "A", prop_type: "Strikeouts", line: 6.5, direction: "over",
      confidence: 64, team: "DET", opponent: "CLE", game_date: "2026-06-26", result: "Pending",
      bet_status: "BET", closing_line: null, clv: null, edge_type: null, key_factors: [],
      blind_projection: null, model_p_over: null, baseline_lean: null, actual_value: null,
      model_version: null });
    const q = fieldsToPick({ fields: { Player: "B" } });
    expect(q.confidence).toBe(null);
    expect(q.bet_status).toBe(null);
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
});
