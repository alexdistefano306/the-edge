import { describe, it, expect, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { normDir, fieldsToPick, listTodaysPicks, listPicksForDates, listAllPicks, healthTimestamps } from "@/lib/airtableServer";

const env = { SUPABASE_URL: "https://proj.supabase.co", SUPABASE_KEY: "svc-key" };

function fakeFetch(body: unknown) {
  return vi.fn(async () => ({ ok: true, status: 200, json: async () => body })) as unknown as typeof fetch;
}

describe("picks read (Supabase-backed)", () => {
  it("normDir normalizes any casing/word", () => {
    expect(normDir("Over")).toBe("over");
    expect(normDir("OVER")).toBe("over");
    expect(normDir("under")).toBe("under");
    expect(normDir("UNDER")).toBe("under");
  });

  it("fieldsToPick maps a flat picks row and keeps null confidence", () => {
    const p = fieldsToPick({ player: "A", prop_type: "Strikeouts", line: 6.5,
      direction: "OVER", confidence_pct: 64, team: "DET", opponent: "CLE",
      game_date: "2026-06-26", result: "Pending", bet_status: "BET" });
    expect(p).toEqual({ player: "A", prop_type: "Strikeouts", line: 6.5, direction: "over",
      confidence: 64, team: "DET", opponent: "CLE", game_date: "2026-06-26", result: "Pending",
      bet_status: "BET", closing_line: null, clv: null, edge_type: null, key_factors: [],
      blind_projection: null, model_p_over: null, baseline_lean: null, actual_value: null,
      model_version: null });
    const q = fieldsToPick({ player: "B" });
    expect(q.confidence).toBe(null);
    expect(q.bet_status).toBe(null);
  });

  it("listTodaysPicks GETs the picks table filtered to today's game_date", async () => {
    const f = fakeFetch([
      { player: "A", prop_type: "Hits", line: 1.5, direction: "Over", confidence_pct: 61, game_date: "2026-06-26" },
    ]);
    const out = await listTodaysPicks("2026-06-26", { fetchImpl: f, env });
    const [url] = (f as unknown as { mock: { calls: [string][] } }).mock.calls[0];
    expect(url).toContain("/rest/v1/picks?select=*&game_date=eq.2026-06-26");
    expect(out).toHaveLength(1);
    expect(out[0].player).toBe("A");
  });

  it("filters by game_date server-side and pages past the page size", async () => {
    const rec = (player: string) => ({ player, prop_type: "Hits", line: 1.5,
      direction: "Over", confidence_pct: 60, game_date: "2026-07-01", result: "Pending" });
    const pages = [[rec("A"), rec("B")], [rec("C")]];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const picks = await listTodaysPicks("2026-07-01", { fetchImpl, env, pageSize: 2 });
    expect(picks).toHaveLength(3);
    expect(urls[0]).toContain("game_date=eq.2026-07-01");
    expect(urls[1]).toContain("offset=2");
  });

  it("fieldsToPick maps CLV fields, preserving zero", () => {
    const p = fieldsToPick({ player: "A", prop_type: "Hits", line: 1.5,
      direction: "Over", game_date: "2026-07-02", closing_line: 1.5, clv: 0 });
    expect(p.closing_line).toBe(1.5);
    expect(p.clv).toBe(0); // matched the close — real data, not null
  });

  it("fieldsToPick leaves CLV null when unscored", () => {
    const p = fieldsToPick({ player: "A", prop_type: "Hits", line: 1.5, direction: "Over", game_date: "2026-07-02" });
    expect(p.closing_line).toBeNull();
    expect(p.clv).toBeNull();
  });

  it("listPicksForDates uses an in.() filter across the requested dates", async () => {
    const rec = (player: string) => ({ player, prop_type: "Hits", line: 1.5,
      direction: "Over", game_date: "2026-07-01", clv: 0.5, closing_line: 2.0 });
    const f = fakeFetch([rec("A"), rec("B")]);
    const picks = await listPicksForDates(["2026-07-01", "2026-07-02"], { fetchImpl: f, env });
    const [url] = (f as unknown as { mock: { calls: [string][] } }).mock.calls[0];
    expect(url).toContain("game_date=in.(2026-07-01,2026-07-02)");
    expect(picks).toHaveLength(2);
    expect(picks[0].clv).toBe(0.5);
  });

  it("fieldsToPick maps the provenance fields (arrays, zeros, absences)", () => {
    const p = fieldsToPick({ player: "A", prop_type: "Hits", line: 1.5,
      direction: "Over", game_date: "2026-07-02", edge_type: "Structural",
      key_factors: ["platoon", "park"], blind_projection: 1.8, model_p_over: 0.5,
      baseline_lean: "Over", actual_value: 0, model_version: "v3.1" });
    expect(p.edge_type).toBe("Structural");
    expect(p.key_factors).toEqual(["platoon", "park"]);
    expect(p.blind_projection).toBe(1.8);
    expect(p.model_p_over).toBe(0.5);
    expect(p.baseline_lean).toBe("Over");
    expect(p.actual_value).toBe(0); // zero is real data
    expect(p.model_version).toBe("v3.1");
  });

  it("fieldsToPick defaults provenance fields when absent", () => {
    const p = fieldsToPick({ player: "A", prop_type: "Hits", line: 1.5, direction: "Over", game_date: "2026-07-02" });
    expect(p.edge_type).toBeNull();
    expect(p.key_factors).toEqual([]);
    expect(p.blind_projection).toBeNull();
    expect(p.model_p_over).toBeNull();
    expect(p.baseline_lean).toBeNull();
    expect(p.actual_value).toBeNull();
    expect(p.model_version).toBeNull();
  });

  it("listAllPicks pages through the whole table with no filter, ordered by game_date desc", async () => {
    const rec = (player: string) => ({ player, prop_type: "Hits", line: 1.5, direction: "Over", game_date: "2026-07-01" });
    const pages = [[rec("A"), rec("B")], [rec("C")]];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const picks = await listAllPicks({ fetchImpl, env, pageSize: 2 });
    expect(picks).toHaveLength(3);
    expect(urls[0]).toContain("/rest/v1/picks?select=*&order=game_date.desc");
    expect(urls[0]).not.toContain("game_date=eq");
    expect(urls[1]).toContain("offset=2");
  });

  it("healthTimestamps issues three limit=1 sorted queries and maps fields", async () => {
    const urls: string[] = [];
    const bodies = [
      [{ closing_captured_at: "2026-07-08T08:00:00Z" }],
      [{ game_date: "2026-07-07" }],
      [],
    ];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, json: async () => bodies.shift() } as Response;
    }) as unknown as typeof fetch;
    const t = await healthTimestamps({ fetchImpl, env });
    expect(t.clvAt).toBe("2026-07-08T08:00:00Z");
    expect(t.gradedAt).toBe("2026-07-07");
    expect(t.settledAt).toBeNull();
    expect(urls[0]).toContain("closing_captured_at=not.is.null");
    expect(urls[1]).toContain("result=neq.Pending");
    expect(urls.every((u) => u.includes("limit=1"))).toBe(true);
  });

  it("healthTimestamps degrades a single failing query to null instead of throwing", async () => {
    let call = 0;
    const fetchImpl = (async () => {
      call++;
      if (call === 2) throw new Error("network blip");
      return { ok: true, json: async () => [] } as Response;
    }) as unknown as typeof fetch;
    const t = await healthTimestamps({ fetchImpl, env });
    expect(t.gradedAt).toBeNull();
  });
});
