import { describe, it, expect, vi } from "vitest";
vi.mock("server-only", () => ({})); // server-only throws outside a Next server context
import { slipToFields, fieldsToSlip, createBet, listBets, updateBet } from "@/lib/airtableServer";
import type { Slip } from "@/lib/betTypes";

const SLIP: Slip = {
  date: "2026-06-24", platform: "Underdog", play_type: "Power", size: 2,
  legs: [{ player: "Tarik Skubal", prop_type: "Strikeouts", line: 6.5, side: "over", american: -137, multiplier: 1, edge: 0.08 }],
  stake: 20, multiplier: 3.5, potential_payout: 70,
  result: "Pending", hits: null, actual_pl: 0, settled_by: null, feed: "reasoning", notes: "",
};

function fakeFetch(body: unknown, ok = true) {
  return vi.fn(async () => ({ ok, status: ok ? 200 : 422, json: async () => body })) as unknown as typeof fetch;
}

describe("airtableServer (Supabase-backed) mapping", () => {
  it("slipToFields maps Slip fields onto the bets row's snake_case columns", () => {
    const f = slipToFields(SLIP);
    expect(f["platform"]).toBe("Underdog");
    expect(f["play_type"]).toBe("Power");
    expect(f["stake"]).toBe(20);
    expect(f["result"]).toBe("Pending");
    expect((f["legs"] as unknown[])[0]).toEqual(SLIP.legs[0]); // legs travel as native jsonb, not a JSON string
  });
  it("fieldsToSlip round-trips a row", () => {
    const row = { id: "row-1", ...slipToFields(SLIP) };
    const s = fieldsToSlip(row);
    expect(s.id).toBe("row-1");
    expect(s.platform).toBe("Underdog");
    expect(s.legs[0].prop_type).toBe("Strikeouts");
    expect(s.stake).toBe(20);
  });
});

describe("airtableServer (Supabase-backed) calls", () => {
  const env = { SUPABASE_URL: "https://proj.supabase.co", SUPABASE_KEY: "svc-key" };

  it("createBet POSTs to the bets endpoint with apikey/auth headers and asks for the row back", async () => {
    const f = fakeFetch([{ id: "row-9", ...slipToFields(SLIP) }]);
    const out = await createBet(SLIP, { fetchImpl: f, env });
    const [url, opts] = (f as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls[0];
    expect(url).toBe("https://proj.supabase.co/rest/v1/bets");
    expect((opts.headers as Record<string, string>).apikey).toBe("svc-key");
    expect((opts.headers as Record<string, string>).Authorization).toBe("Bearer svc-key");
    expect((opts.headers as Record<string, string>).Prefer).toBe("return=representation");
    expect(opts.method).toBe("POST");
    expect(out.id).toBe("row-9");
  });

  it("listBets GETs the bets table ordered by date and maps rows", async () => {
    const f = fakeFetch([{ id: "row-1", ...slipToFields(SLIP) }]);
    const out = await listBets({ fetchImpl: f, env });
    const [url] = (f as unknown as { mock: { calls: [string][] } }).mock.calls[0];
    expect(url).toContain("/rest/v1/bets?select=*&order=date.desc");
    expect(out).toHaveLength(1);
    expect(out[0].id).toBe("row-1");
  });

  it("listBets pages past the page size so the ledger never silently truncates", async () => {
    const row = (id: string) => ({ id, ...slipToFields(SLIP) });
    const pages = [
      Array.from({ length: 2 }, (_, i) => row(`r${i}`)), // full page (== pageSize) -> fetch again
      [row("r2")],                                        // short page -> stop
    ];
    const urls: string[] = [];
    const fetchImpl = (async (url: string) => {
      urls.push(String(url));
      return { ok: true, status: 200, json: async () => pages.shift() } as Response;
    }) as unknown as typeof fetch;
    const slips = await listBets({ fetchImpl, env, pageSize: 2 });
    expect(slips).toHaveLength(3);
    expect(urls[0]).toContain("limit=2&offset=0");
    expect(urls[1]).toContain("limit=2&offset=2");
  });

  it("updateBet PATCHes the row by id filter", async () => {
    const f = fakeFetch([{ id: "row-1", ...slipToFields(SLIP), result: "Win", actual_pl: 50 }]);
    await updateBet("row-1", { result: "Win", actual_pl: 50, settled_by: "manual" }, { fetchImpl: f, env });
    const [url, opts] = (f as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls[0];
    expect(url).toBe("https://proj.supabase.co/rest/v1/bets?id=eq.row-1");
    expect(opts.method).toBe("PATCH");
    expect((JSON.parse(opts.body as string))["result"]).toBe("Win");
  });

  it("updateBet throws when Postgres returns no matching row", async () => {
    const f = fakeFetch([]);
    await expect(updateBet("missing", { result: "Win" }, { fetchImpl: f, env })).rejects.toThrow(/not found/i);
  });

  it("throws a clear error on a non-ok response", async () => {
    const f = fakeFetch({ message: "boom" }, false);
    await expect(createBet(SLIP, { fetchImpl: f, env })).rejects.toThrow(/supabase/i);
  });

  it("throws a clear config error when Supabase env is missing (degrade path callers catch)", async () => {
    const emptyEnv = { SUPABASE_URL: "", SUPABASE_KEY: "" };
    await expect(listBets({ env: emptyEnv })).rejects.toThrow(/supabase env not configured/i);
  });
});
