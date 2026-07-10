import { describe, it, expect, afterEach, vi } from "vitest";
import { loadScorecard } from "@/lib/scorecard";

afterEach(() => {
  vi.unstubAllGlobals();
  delete process.env.SCORECARD_BLOB_URL;
});

describe("loadScorecard", () => {
  it("returns null when SCORECARD_BLOB_URL is unset", async () => {
    delete process.env.SCORECARD_BLOB_URL;
    expect(await loadScorecard()).toBeNull();
  });

  it("returns the parsed object on a happy-path fetch", async () => {
    process.env.SCORECARD_BLOB_URL = "https://blob.example/skill/scorecard.json";
    const sc = { decided: 14, unders_hit_rate: 0.63, working: ["platoon"] };
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => sc })));
    expect(await loadScorecard()).toEqual(sc);
  });

  it("returns null on a non-OK response", async () => {
    process.env.SCORECARD_BLOB_URL = "https://blob.example/skill/scorecard.json";
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 404, json: async () => ({}) })));
    expect(await loadScorecard()).toBeNull();
  });

  it("returns null when fetch throws", async () => {
    process.env.SCORECARD_BLOB_URL = "https://blob.example/skill/scorecard.json";
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("network"); }));
    expect(await loadScorecard()).toBeNull();
  });

  it("returns null on invalid JSON", async () => {
    process.env.SCORECARD_BLOB_URL = "https://blob.example/skill/scorecard.json";
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => { throw new SyntaxError("bad json"); } })));
    expect(await loadScorecard()).toBeNull();
  });
});
