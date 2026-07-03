import { describe, it, expect } from "vitest";
import { summarizeClv } from "@/lib/clv";
import type { SkillPick } from "@/lib/airtableServer";

function pk(clv: number | null, bet_status: string | null, prop_type = "Strikeouts"): SkillPick {
  return { player: "A", prop_type, line: 6.5, direction: "over", confidence: 65,
    team: null, opponent: null, game_date: "2026-07-02", result: "Pending",
    bet_status, closing_line: clv == null ? null : 6.5 + clv, clv,
    edge_type: null, key_factors: [], blind_projection: null, model_p_over: null,
    baseline_lean: null, actual_value: null, model_version: null };
}

describe("summarizeClv", () => {
  it("counts beat/matched/behind and averages only scored picks", () => {
    const s = summarizeClv([pk(0.5, "BET"), pk(0, "BET"), pk(-1.0, "NO BET"), pk(null, "BET")]);
    expect(s.scored).toBe(3);                       // null CLV excluded
    expect(s.beat).toBe(1);
    expect(s.matched).toBe(1);
    expect(s.behind).toBe(1);
    expect(s.avgClv).toBeCloseTo((0.5 + 0 - 1.0) / 3, 6);
  });
  it("splits BET-ish vs NO BET for the selectivity row", () => {
    const s = summarizeClv([pk(0.5, "STRONG BET"), pk(0.5, "BET"), pk(-0.5, "NO BET")]);
    expect(s.bet!.scored).toBe(2);
    expect(s.bet!.avgClv).toBeCloseTo(0.5, 6);
    expect(s.bet!.beatRate).toBeCloseTo(1, 6);
    expect(s.noBet!.scored).toBe(1);
    expect(s.noBet!.avgClv).toBeCloseTo(-0.5, 6);
  });
  it("groups are null when empty; unstatused picks count in totals only", () => {
    const s = summarizeClv([pk(0.5, null)]);
    expect(s.scored).toBe(1);
    expect(s.bet).toBeNull();
    expect(s.noBet).toBeNull();
  });
  it("byPropType breaks down per prop", () => {
    const s = summarizeClv([pk(0.5, "BET", "Hits"), pk(-0.5, "BET", "Hits"), pk(1.0, "BET")]);
    expect(s.byPropType["Hits"].scored).toBe(2);
    expect(s.byPropType["Hits"].avgClv).toBeCloseTo(0, 6);
    expect(s.byPropType["Strikeouts"].avgClv).toBeCloseTo(1.0, 6);
  });
});
