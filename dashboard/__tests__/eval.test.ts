import { describe, it, expect } from "vitest";
import { summarizeEval, REVIEW_SAMPLE } from "@/lib/eval";
import type { SkillPick } from "@/lib/airtableServer";

function pk(o: Partial<SkillPick>): SkillPick {
  return { player: "A", prop_type: "Strikeouts", line: 6.5, direction: "over",
    confidence: 65, team: null, opponent: null, game_date: "2026-07-02",
    result: "Pending", bet_status: "BET", closing_line: null, clv: null,
    edge_type: null, key_factors: [], blind_projection: null, model_p_over: null,
    baseline_lean: null, actual_value: null, model_version: "v3.1", ...o };
}

describe("summarizeEval", () => {
  it("decided excludes Push and Pending; hit rate over decided only", () => {
    const s = summarizeEval([pk({ result: "Win" }), pk({ result: "Loss" }),
                             pk({ result: "Push" }), pk({ result: "Pending" })]);
    expect(s.totalPicks).toBe(4);
    expect(s.decided).toBe(2);
    expect(s.hitRate).toBeCloseTo(0.5, 6);
    expect(s.smallSample).toBe(true);
  });
  it("slices by confidence decade, edge type, factor tag, prop type — with avg CLV", () => {
    const s = summarizeEval([
      pk({ result: "Win", confidence: 68, edge_type: "Structural", key_factors: ["platoon", "park"], clv: 0.5 }),
      pk({ result: "Loss", confidence: 61, edge_type: "Structural", key_factors: ["platoon"], clv: -0.5 }),
      pk({ result: "Win", confidence: 72, edge_type: "Situational", key_factors: ["weather"], prop_type: "Hits", clv: null }),
    ]);
    expect(s.byConfidence["60s"].decided).toBe(2);
    expect(s.byConfidence["60s"].hitRate).toBeCloseTo(0.5, 6);
    expect(s.byEdgeType["Structural"].avgClv).toBeCloseTo(0, 6);
    expect(s.byFactor["platoon"].decided).toBe(2);
    expect(s.byFactor["park"].wins).toBe(1);
    expect(s.byPropType["Hits"].hitRate).toBeCloseTo(1, 6);
    expect(s.byPropType["Hits"].avgClv).toBeNull();     // no scored CLV in that group
  });
  it("skill-vs-model: agreement rate and who wins disagreements", () => {
    const s = summarizeEval([
      pk({ result: "Win", direction: "over", model_p_over: 0.6 }),    // agree
      pk({ result: "Win", direction: "under", model_p_over: 0.6 }),   // disagree, skill right
      pk({ result: "Loss", direction: "under", model_p_over: 0.7 }),  // disagree, model right
      pk({ result: "Win", direction: "over", model_p_over: null }),   // not comparable
    ]);
    expect(s.skillModel!.compared).toBe(3);
    expect(s.skillModel!.agreeRate).toBeCloseTo(1 / 3, 6);
    expect(s.skillModel!.disagreements).toBe(2);
    expect(s.skillModel!.skillRightOnDisagree).toBe(1);
  });
  it("baseline correct rate and blind-projection MAE", () => {
    const s = summarizeEval([
      pk({ result: "Win", direction: "over", baseline_lean: "Over",
           blind_projection: 7.0, actual_value: 8 }),                  // baseline right; |7-8|=1
      pk({ result: "Loss", direction: "over", baseline_lean: "Over",
           blind_projection: 6.0, actual_value: 5 }),                  // baseline wrong; |6-5|=1
    ]);
    expect(s.baselineCorrectRate).toBeCloseTo(0.5, 6);
    expect(s.blindMae).toBeCloseTo(1.0, 6);
    expect(s.blindMaeCount).toBe(2);
  });
  it("completeness covers v3.1+ picks only and counts per-field misses", () => {
    const s = summarizeEval([
      pk({ edge_type: "Structural", key_factors: ["park"], blind_projection: 7,
           model_version: "v3.1" }),                                    // complete
      pk({ model_version: "v3.0" }),                                    // pre-contract: excluded
      pk({ edge_type: null, key_factors: [], blind_projection: null, model_version: "v3.1" }),
    ]);
    expect(s.completeness!.total).toBe(2);
    expect(s.completeness!.missing["Edge Type"]).toBe(1);
    expect(s.completeness!.missing["Key Factors"]).toBe(1);
    expect(s.completeness!.missing["Blind Projection"]).toBe(1);
  });
  it("review banner fires at REVIEW_SAMPLE decided picks on the current version", () => {
    const old = Array.from({ length: 30 }, () => pk({ result: "Win", model_version: "v3.0", game_date: "2026-06-01" }));
    const cur = Array.from({ length: REVIEW_SAMPLE }, () => pk({ result: "Loss", model_version: "v3.1", game_date: "2026-07-02" }));
    const s = summarizeEval([...old, ...cur]);
    expect(s.currentVersion).toBe("v3.1");
    expect(s.decidedCurrentVersion).toBe(REVIEW_SAMPLE);
    expect(s.reviewDue).toBe(true);
    expect(summarizeEval([...old, ...cur.slice(1)]).reviewDue).toBe(false);
  });
  it("excludes pre-v3 picks from every section", () => {
    const v2 = pk({ model_version: "v2.1", result: "Win" });
    const v3 = pk({ model_version: "v3.2", result: "Loss" });
    const s = summarizeEval([v2, v2, v2, v3]);
    expect(s.totalPicks).toBe(1);          // v2 rows invisible
    expect(s.decided).toBe(1);
    expect(s.hitRate).toBe(0);             // the v2 Wins must not inflate it
  });
});
