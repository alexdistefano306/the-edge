import { describe, it, expect } from "vitest";
import { buildLegs, gameKey, correlationGroups, allHitProb, slipEV, bestBook, routePlan, kellyStake, shrinkProb, offeredOn, antiCorrelatedPairs, flexSlipEV } from "@/lib/slipBuilder";
import type { Prop } from "@/lib/types";
import type { SkillPick } from "@/lib/airtableServer";

function prop(o: Partial<Prop> & { player: string; prop_type: string; line: number }): Prop {
  return {
    id: `${o.player}-${o.prop_type}-${o.line}`, player: o.player, player_id: null,
    team: o.team ?? "DET", opponent: o.opponent ?? "CLE", venue: null,
    prop_type: o.prop_type, line: o.line, book: null, projectable: true, in_focus: true,
    rank: 1, prerank_score: null,
    projection: { mu: 0, prob_over: o.projection?.prob_over ?? 0.6, variance_class: "med", lean: "OVER", cal_p: null },
    inputs: null, recent_form: null, splits: null, opponent_context: null, conditions: null,
    matchup: null, line_history: [], data_gaps: [], skip_reason: null,
    edge: o.edge ?? { my_p: 0.6, side: "over",
      best: { platform: "Underdog", breakeven: 0.5, edge: 0.1, source: "underdog_real", american: -120, multiplier: 1.08 },
      by_platform: { Underdog: { breakeven: 0.5, edge: 0.1, source: "underdog_real", american: -120, multiplier: 1.08 } } },
  } as Prop;
}

const pick = (player: string, prop_type: string, line: number, confidence: number, team = "DET", opponent = "CLE",
              direction: "over" | "under" = "over"): SkillPick =>
  ({ player, prop_type, line, direction, confidence, team, opponent, game_date: "2026-06-26", result: "Pending", bet_status: "BET",
    closing_line: null, clv: null, edge_type: null, key_factors: [], blind_projection: null,
    model_p_over: null, baseline_lean: null, actual_value: null, model_version: null });

describe("buildLegs", () => {
  it("uses the side-consistent probability for under-lean legs with no logged pick", () => {
    const p = prop({ player: "U", prop_type: "Strikeouts", line: 6.5 });
    p.projection = { mu: 5.1, prob_over: 0.38, variance_class: "med", lean: "UNDER", cal_p: null };
    p.edge = { my_p: 0.62, side: "under",
      best: { platform: "Underdog", breakeven: 0.55, edge: 0.07, source: "underdog_real", american: -130, multiplier: 1.0 },
      by_platform: { Underdog: { breakeven: 0.55, edge: 0.07, source: "underdog_real", american: -130, multiplier: 1.0 } } };
    const legs = buildLegs([p], []);
    expect(legs[0].side).toBe("under");
    expect(legs[0].prob).toBeCloseTo(0.572, 4);   // shrunk 0.62; NOT 0.38 (prob_over)
  });
  it("overlays confidence onto focus legs and flags un-logged ones", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 64)]);
    const a = legs.find((l) => l.player === "A")!;
    const b = legs.find((l) => l.player === "B")!;
    expect(a.confidence).toBe(64);
    expect(a.prob).toBeCloseTo(0.584, 4);   // shrunk 0.64
    expect(a.hasLoggedPick).toBe(true);
    expect(a.bet_status).toBe("BET");
    expect(b.bet_status).toBe(null);
    expect(b.confidence).toBe(null);
    expect(b.hasLoggedPick).toBe(false);
    expect(b.prob).toBeCloseTo(0.56, 4);   // shrunk board my_p fallback
    expect(a.bestPlatform).toBe("Underdog");
  });
  it("skips props with no edge", () => {
    const noEdge = prop({ player: "C", prop_type: "Hits", line: 1.5 });
    (noEdge as { edge: unknown }).edge = null;
    expect(buildLegs([noEdge], [])).toHaveLength(0);
  });
  it("matches a pick to its board prop even when the revealed line differs (line is NOT a join key)", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];
    // The skill reasons blind and reveals its own line (1.0) — different from the board's 1.5.
    const legs = buildLegs(props, [pick("A", "Hits", 1.0, 64)]);
    expect(legs[0].hasLoggedPick).toBe(true);
    expect(legs[0].confidence).toBe(64);
    expect(legs[0].line).toBe(1.0);
  });
  it("a logged pick's direction and line override the board lean", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];   // board lean: over
    const legs = buildLegs(props, [pick("A", "Hits", 2.5, 70, "DET", "CLE", "under")]);
    expect(legs[0].side).toBe("under");        // skill's call wins
    expect(legs[0].line).toBe(2.5);            // the line the skill revealed (what you bet)
    expect(legs[0].prob).toBeCloseTo(0.62, 4); // shrunk 0.70; confidence applies to the pick's side
    expect(legs[0].sideMismatch).toBe(true);   // board leaned over — flag it
  });
  it("no mismatch flag when pick and board agree; unlogged legs never mismatch", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 64)]);
    expect(legs.find((l) => l.player === "A")!.sideMismatch).toBe(false);
    expect(legs.find((l) => l.player === "B")!.sideMismatch).toBe(false);
  });
  it("a pick with no logged line (0) keeps the board line", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 0, 64)]);
    expect(legs[0].line).toBe(1.5);
  });
});

describe("shrinkProb", () => {
  it("shrinks toward a coin flip by the shrink factor", () => {
    expect(shrinkProb(0.70)).toBeCloseTo(0.62, 6);   // 0.5 + 0.2*0.6
    expect(shrinkProb(0.30)).toBeCloseTo(0.38, 6);
    expect(shrinkProb(0.5)).toBeCloseTo(0.5, 6);
  });
  it("buildLegs applies it to both logged confidence and the board fallback", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 }),
                   prop({ player: "B", prop_type: "Hits", line: 1.5 })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 70)]);
    expect(legs.find((l) => l.player === "A")!.prob).toBeCloseTo(0.62, 4);  // shrunk 0.70
    expect(legs.find((l) => l.player === "A")!.confidence).toBe(70);        // raw for display
    expect(legs.find((l) => l.player === "B")!.prob).toBeCloseTo(0.56, 4);  // shrunk my_p 0.6
  });
});

describe("correlation", () => {
  it("gameKey is order-independent", () => {
    expect(gameKey({ team: "DET", opponent: "CLE" })).toBe(gameKey({ team: "CLE", opponent: "DET" }));
  });
  it("groups same-game legs (>=2) only", () => {
    const props = [
      prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
      prop({ player: "B", prop_type: "Hits", line: 1.5, team: "CLE", opponent: "DET" }),
      prop({ player: "C", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" }),
    ];
    const groups = correlationGroups(buildLegs(props, []));
    expect(groups).toHaveLength(1);
    expect(groups[0]).toHaveLength(2);
  });
});

describe("allHitProb + EV", () => {
  it("independent legs multiply", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "C", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60, "DET", "CLE"), pick("C", "Hits", 1.5, 50, "NYY", "BOS")]);
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5, 4);  // no same-game pair -> no haircut
  });
  it("cross-team same-game legs get the light haircut", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "B", prop_type: "Runs", line: 0.5, team: "CLE", opponent: "DET" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60, "DET", "CLE"), pick("B", "Runs", 0.5, 50, "CLE", "DET")]);
    // shrunk probs 0.56, 0.5; 2 teams in one game -> one light haircut 1-(1-0.9)/2 = 0.95
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5 * 0.95, 4);
  });
  it("same-team stacks get the full haircut per extra leg", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "B", prop_type: "Total Bases", line: 1.5, team: "DET", opponent: "CLE" })];
    const legs = buildLegs(props, [pick("A", "Hits", 1.5, 60), pick("B", "Total Bases", 1.5, 50)]);
    // one team, 2 legs -> one full 0.9 haircut, no cross-team factor
    expect(allHitProb(legs, 0.9)).toBeCloseTo(0.56 * 0.5 * 0.9, 4);
  });
  it("slipEV = allHitProb*payout - stake", () => {
    expect(slipEV(20, 3.5, 0.5)).toBeCloseTo(0.5 * 20 * 3.5 - 20, 4);  // = +15
  });
});

describe("antiCorrelatedPairs", () => {
  it("flags K-over vs opposing-hitter-over in the same game", () => {
    const props = [prop({ player: "P", prop_type: "Strikeouts", line: 6.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "H", prop_type: "Hits", line: 1.5, team: "CLE", opponent: "DET" })];
    const legs = buildLegs(props, []);
    const pairs = antiCorrelatedPairs(legs);
    expect(pairs).toHaveLength(1);
    expect(pairs[0][0].player).toBe("P");
    expect(pairs[0][1].player).toBe("H");
  });
  it("no flag for same-team or different-game combos", () => {
    const props = [prop({ player: "P", prop_type: "Strikeouts", line: 6.5, team: "DET", opponent: "CLE" }),
                   prop({ player: "H", prop_type: "Hits", line: 1.5, team: "NYY", opponent: "BOS" })];
    expect(antiCorrelatedPairs(buildLegs(props, []))).toHaveLength(0);
  });
});

describe("flexSlipEV", () => {
  it("PP Flex 3 at p=0.6 each: exact tier enumeration", () => {
    // all-hit 0.6^3 pays 3x; exactly-2 (3 x 0.6^2 x 0.4) pays 1.0x; else 0.
    const expReturn = Math.pow(0.6, 3) * 3 + 3 * 0.36 * 0.4 * 1.0;
    expect(flexSlipEV("PrizePicks", 10, 3, [0.6, 0.6, 0.6], [1, 1, 1]))
      .toBeCloseTo(10 * expReturn - 10, 4);
  });
  it("degenerate certainty sanity check", () => {
    expect(flexSlipEV("PrizePicks", 10, 3, [1, 1, 1], [1, 1, 1])).toBeCloseTo(20, 4); // 10*3-10
  });
});

describe("kellyStake", () => {
  it("fractional-Kelly stake from win prob, multiplier, bankroll", () => {
    // p=0.6, mult=3.5 -> b=2.5; f* = 0.6 - 0.4/2.5 = 0.44; 0.25 Kelly of $1000 = 110
    expect(kellyStake(0.6, 3.5, 1000, 0.25)).toBeCloseTo(1000 * 0.25 * 0.44, 4);
  });
  it("returns 0 when the edge is non-positive or the multiplier <= 1", () => {
    expect(kellyStake(0.3, 2, 1000, 0.25)).toBe(0);   // f* = 0.3 - 0.7/1 = -0.4 -> 0
    expect(kellyStake(0.6, 1, 1000, 0.25)).toBe(0);   // b = 0 -> no edge
  });
});

describe("routing", () => {
  function legOn(player: string, platform: string): import("@/lib/slipBuilder").BuilderLeg {
    return { player, team: "DET", opponent: "CLE", prop_type: "Hits", line: 1.5, side: "over",
      confidence: 60, bet_status: "BET", prob: 0.6, hasLoggedPick: true, sideMismatch: false,
      byPlatform: {}, bestPlatform: platform, american: -120 };
  }
  it("bestBook returns the leg's best platform", () => {
    expect(bestBook(legOn("A", "Underdog"))).toBe("Underdog");
  });
  it("routePlan groups legs by book and splits out single-bet books", () => {
    const plan = routePlan([legOn("A", "Underdog"), legOn("B", "Underdog"), legOn("C", "PrizePicks"), legOn("D", "Fliff")]);
    expect(plan.byBook["Underdog"]).toHaveLength(2);
    expect(plan.byBook["PrizePicks"]).toHaveLength(1);
    expect(plan.singles.map((l) => l.player)).toEqual(["D"]);   // Fliff -> single-bet book
    expect(plan.byBook["Fliff"]).toBeUndefined();
  });
});

describe("offeredOn", () => {
  it("true only when the leg has pricing for that platform", () => {
    const props = [prop({ player: "A", prop_type: "Hits", line: 1.5 })];  // Underdog-only fixture
    const [leg] = buildLegs(props, []);
    expect(offeredOn(leg, "Underdog")).toBe(true);
    expect(offeredOn(leg, "PrizePicks")).toBe(false);
  });
});
