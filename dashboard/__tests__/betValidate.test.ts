import { describe, it, expect } from "vitest";
import { buildSlipFromInput, validatePatch } from "@/lib/betValidate";
import { etDateString } from "@/lib/dates";

const goodInput = {
  date: "2026-06-24", platform: "Underdog", play_type: "Power",
  legs: [
    { player: "A", prop_type: "Strikeouts", line: 6.5, side: "over", american: -137, multiplier: 1, edge: 0.08 },
    { player: "B", prop_type: "Hits", line: 1.5, side: "under", american: 120, multiplier: 1.2, edge: 0.05 },
  ],
  stake: 20,
};

describe("buildSlipFromInput", () => {
  it("derives size, multiplier, payout, and Pending defaults", () => {
    const s = buildSlipFromInput(goodInput);
    expect(s.size).toBe(2);
    expect(s.multiplier).toBeCloseTo(3.5 * 1 * 1.2, 4); // UD 2-pick base * leg mults
    expect(s.potential_payout).toBeCloseTo(20 * 3.5 * 1.2, 4);
    expect(s.result).toBe("Pending");
    expect(s.actual_pl).toBe(0);
    expect(s.settled_by).toBe(null);
  });
  it("rejects empty legs", () => {
    expect(() => buildSlipFromInput({ ...goodInput, legs: [] })).toThrow(/leg/i);
  });
  it("rejects non-positive stake", () => {
    expect(() => buildSlipFromInput({ ...goodInput, stake: 0 })).toThrow(/stake/i);
  });
  it("rejects an unknown platform", () => {
    expect(() => buildSlipFromInput({ ...goodInput, platform: "DraftKings" })).toThrow(/platform/i);
  });
  it("defaults the slip date to the ET calendar date (evening UTC rollover guard)", () => {
    const slip = buildSlipFromInput({ ...goodInput, date: undefined });
    expect(slip.date).toBe(etDateString());
  });
  it("feed defaults to reasoning and accepts explicit tags", () => {
    // goodInput is the file's minimal valid input (2 legs on Underdog Power).
    expect(buildSlipFromInput(goodInput).feed).toBe("reasoning");
    expect(buildSlipFromInput({ ...goodInput, feed: "market-ev" }).feed).toBe("market-ev");
    expect(buildSlipFromInput({ ...goodInput, feed: "junk" }).feed).toBe("reasoning");  // unknown -> default
  });
});

describe("validatePatch", () => {
  it("accepts a Win override and computes P/L when no manual value given", () => {
    const p = validatePatch({ result: "Win" }, { stake: 20, multiplier: 3.5 });
    expect(p.result).toBe("Win");
    expect(p.actual_pl).toBeCloseTo(50, 4); // 20*3.5 - 20
    expect(p.settled_by).toBe("manual");
  });
  it("uses the manual P/L for a Partial", () => {
    const p = validatePatch({ result: "Partial", actual_pl: 7 }, { stake: 20, multiplier: 3.5 });
    expect(p.actual_pl).toBe(7);
  });
  it("rejects an unknown result", () => {
    expect(() => validatePatch({ result: "Pushed" }, { stake: 20, multiplier: 3.5 })).toThrow(/result/i);
  });
});
