import { describe, it, expect } from "vitest";
import {
  multiplierFor, potentialPayout, plForResult, summarizeLedger, flexReturnMultiplier,
} from "@/lib/ledger";
import type { Slip } from "@/lib/betTypes";

describe("ledger payout math (TS twin of edge/ledger.py)", () => {
  it("PrizePicks Power uses flat base", () => {
    expect(multiplierFor("PrizePicks", "Power", 3, [1, 1, 1])).toBeCloseTo(6, 4);
    expect(multiplierFor("PrizePicks", "Flex", 6, [])).toBeCloseTo(12.5, 4);
  });
  it("Underdog scales base by product of leg multipliers", () => {
    expect(multiplierFor("Underdog", "Power", 3, [1, 1, 1])).toBeCloseTo(6.5, 4);
    expect(multiplierFor("Underdog", "Power", 3, [1.2, 1, 1])).toBeCloseTo(7.8, 4);
    expect(multiplierFor("Underdog", "Flex", 4, [1, 1, 1, 1])).toBeCloseTo(6, 4);
  });
  it("single-bet book uses american odds as decimal", () => {
    expect(multiplierFor("Fliff", "Power", 1, [], -110)).toBeCloseTo(1.9091, 4);
  });
  it("potentialPayout = stake * multiplier", () => {
    expect(potentialPayout(20, 6.5)).toBeCloseTo(130, 4);
  });
  it("plForResult: win = payout-stake, loss = -stake, partial = manual", () => {
    expect(plForResult("Win", 20, 6.5, null)).toBeCloseTo(110, 4);
    expect(plForResult("Loss", 20, 6.5, null)).toBeCloseTo(-20, 4);
    expect(plForResult("Partial", 20, 6.5, 5)).toBeCloseTo(5, 4);
    expect(plForResult("Pending", 20, 6.5, null)).toBe(0);
  });
});

describe("flexReturnMultiplier", () => {
  it("PrizePicks pays the flat table and null below it", () => {
    expect(flexReturnMultiplier("PrizePicks", 5, 4, 1)).toBe(2.0);
    expect(flexReturnMultiplier("PrizePicks", 5, 3, 1)).toBe(0.4);
    expect(flexReturnMultiplier("PrizePicks", 5, 2, 1)).toBeNull();
  });
  it("Underdog scales the miss tier by surviving legs' multipliers", () => {
    expect(flexReturnMultiplier("Underdog", 5, 4, 1.2)).toBeCloseTo(2.5 * 1.2, 6);
    expect(flexReturnMultiplier("Underdog", 5, 3, 1)).toBeNull();   // 2 misses at size 5: no tier
  });
});

describe("summarizeLedger", () => {
  const slip = (o: Partial<Slip>): Slip => ({
    date: "2026-06-24", platform: "Underdog", play_type: "Power", size: 2,
    legs: [], stake: 20, multiplier: 3.5, potential_payout: 70,
    result: "Pending", hits: null, actual_pl: 0, settled_by: null, feed: "reasoning", ...o,
  });
  it("computes P/L, ROI, and W-L-P over settled slips only", () => {
    const s = summarizeLedger([
      slip({ result: "Win", actual_pl: 50 }),
      slip({ result: "Loss", actual_pl: -20 }),
      slip({ result: "Partial", actual_pl: 5 }),
      slip({ result: "Pending", actual_pl: 0 }),
    ]);
    expect(s.pl).toBeCloseTo(35, 4);          // 50 - 20 + 5
    expect(s.staked).toBeCloseTo(60, 4);      // settled stakes: 20*3
    expect(s.roi).toBeCloseTo(35 / 60, 4);
    expect(s.wins).toBe(1);
    expect(s.losses).toBe(1);
    expect(s.partials).toBe(1);
    expect(s.pending).toBe(1);
  });
  it("ROI is 0 when nothing settled", () => {
    expect(summarizeLedger([slip({})]).roi).toBe(0);
  });
  it("per-feed summaries come from filtering before summarizing", () => {
    const slips = [
      slip({ feed: "reasoning" as const, result: "Win" as const, stake: 10, multiplier: 3, actual_pl: 20 }),
      slip({ feed: "market-ev" as const, result: "Loss" as const, stake: 10, multiplier: 3, actual_pl: -10 }),
    ];
    const mkt = summarizeLedger(slips.filter((s) => s.feed === "market-ev"));
    expect(mkt.pl).toBe(-10);
    expect(mkt.wins).toBe(0);
    expect(summarizeLedger(slips).pl).toBe(10);
  });
});
