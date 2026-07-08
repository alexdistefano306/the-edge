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

describe("airtableServer mapping", () => {
  it("slipToFields serializes legs as JSON and maps names", () => {
    const f = slipToFields(SLIP);
    expect(f["Platform"]).toBe("Underdog");
    expect(f["Play Type"]).toBe("Power");
    expect(f["Stake"]).toBe(20);
    expect(f["Result"]).toBe("Pending");
    expect(JSON.parse(f["Legs"] as string)[0].player).toBe("Tarik Skubal");
  });
  it("fieldsToSlip round-trips a record", () => {
    const rec = { id: "rec1", fields: slipToFields(SLIP) };
    const s = fieldsToSlip(rec);
    expect(s.id).toBe("rec1");
    expect(s.platform).toBe("Underdog");
    expect(s.legs[0].prop_type).toBe("Strikeouts");
    expect(s.stake).toBe(20);
  });
});

describe("airtableServer calls", () => {
  const env = { AIRTABLE_API_KEY: "k", AIRTABLE_BASE_ID: "appX", AIRTABLE_BETS_TABLE_ID: "tblY" };
  it("createBet POSTs to the right URL with auth", async () => {
    const f = fakeFetch({ id: "rec9", fields: slipToFields(SLIP) });
    const out = await createBet(SLIP, { fetchImpl: f, env });
    const [url, opts] = (f as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls[0];
    expect(url).toBe("https://api.airtable.com/v0/appX/tblY");
    expect((opts.headers as Record<string, string>).Authorization).toBe("Bearer k");
    expect(opts.method).toBe("POST");
    expect(out.id).toBe("rec9");
  });
  it("listBets GETs and maps records", async () => {
    const f = fakeFetch({ records: [{ id: "rec1", fields: slipToFields(SLIP) }] });
    const out = await listBets({ fetchImpl: f, env });
    expect(out).toHaveLength(1);
    expect(out[0].id).toBe("rec1");
  });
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
  it("updateBet PATCHes a single record by id", async () => {
    const f = fakeFetch({ id: "rec1", fields: slipToFields(SLIP) });
    await updateBet("rec1", { result: "Win", actual_pl: 50, settled_by: "manual" }, { fetchImpl: f, env });
    const [url, opts] = (f as unknown as { mock: { calls: [string, RequestInit][] } }).mock.calls[0];
    expect(url).toBe("https://api.airtable.com/v0/appX/tblY/rec1");
    expect(opts.method).toBe("PATCH");
    expect((JSON.parse(opts.body as string).fields)["Result"]).toBe("Win");
  });
  it("throws on a non-ok response", async () => {
    const f = fakeFetch({ error: "boom" }, false);
    await expect(createBet(SLIP, { fetchImpl: f, env })).rejects.toThrow(/airtable/i);
  });
});
