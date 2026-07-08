import { describe, it, expect } from "vitest";
import { evSlipProb, samePlatform } from "@/lib/evBoard";
import type { EvRow } from "@/lib/evBoard";

const row = (p: number, platform = "Underdog"): EvRow => ({
  player: "A", prop_type: "Hits", line: 1.5, side: "over", dfs_platform: platform,
  dfs_breakeven: 0.53, consensus_p: p, market_edge: p - 0.53, books: ["dk"],
  line_match: true, book_line: 1.5,
});

describe("EV slip math", () => {
  it("slip win probability is the product of consensus probabilities", () => {
    expect(evSlipProb([row(0.6), row(0.55)])).toBeCloseTo(0.33, 6);
  });
  it("samePlatform guards mixed-platform slips", () => {
    expect(samePlatform([row(0.6), row(0.55)])).toBe(true);
    expect(samePlatform([row(0.6), row(0.55, "PrizePicks")])).toBe(false);
  });
});
