import { describe, it, expect } from "vitest";
import { buildExport } from "@/lib/exportList";
import type { Prop } from "@/lib/types";

const rated: Prop = {
  id: "a", player: "Alpha", player_id: 1, team: "NYY", opponent: "BOS", venue: "x",
  prop_type: "Hits", line: 1.5, book: "UD", projectable: true, in_focus: true, rank: 1, prerank_score: 0.3,
  projection: { mu: 1.8, prob_over: 0.82, variance_class: "stable", lean: "OVER", cal_p: null },
  inputs: { model: "hitter_per_pa" }, recent_form: null, splits: null,
  opponent_context: null, conditions: null, matchup: null,
  line_history: [], data_gaps: [], skip_reason: null,
};
const unrated: Prop = { ...rated, id: "b", projectable: false, projection: null, skip_reason: "no_projector" };

function exportProp(): Prop {
  return {
    id: "p-strikeouts-6.5", player: "P", player_id: 1, team: "DET", opponent: "CLE",
    venue: null, prop_type: "Strikeouts", line: 6.5, book: "Underdog",
    projectable: true, in_focus: true, rank: 1, prerank_score: null,
    projection: { mu: 6.2, prob_over: 0.71, variance_class: "stable", lean: "OVER", cal_p: null },
    inputs: { model: "pitcher_k" },
    recent_form: { stat_key: "strikeOuts", sample: 2, over_count: 1, over_rate_vs_current_line: 0.5,
      l5_avg: 6.0, l15_avg: 5.8,
      games: [{ date: "2026-06-28", opp: "CLE", value: 7, over: true },
              { date: "2026-06-22", opp: "KC", value: 5, over: false }] },
    splits: null, opponent_context: null, conditions: null,
    matchup: { lineup: { slot: 2, posted: true } },
    line_history: [], data_gaps: [], skip_reason: null, edge: null,
  } as Prop;
}

describe("buildExport", () => {
  it("includes only rated props and WITHHOLDS the line by default", () => {
    const out = buildExport([rated, unrated]).props;
    expect(out.length).toBe(1);
    expect(out[0].player).toBe("Alpha");
    expect("line" in out[0]).toBe(false);
    expect((out[0].projection as { variance_class: string }).variance_class).toBe("stable");
  });
  it("includes the line only when explicitly opted in", () => {
    const out = buildExport([rated], true).props;
    expect(out[0].line).toBe(1.5);
  });
  it("blind export strips every line-derived field", () => {
    const [item] = buildExport([exportProp()]).props;   // includeLines defaults false
    expect(item.line).toBeUndefined();
    expect(item.projection).toEqual({ mu: 6.2, variance_class: "stable" });      // no prob_over/lean
    const rf = item.recent_form as Record<string, unknown>;
    expect(rf.over_count).toBeUndefined();
    expect(rf.over_rate_vs_current_line).toBeUndefined();
    expect((rf.games as Record<string, unknown>[])[0]).toEqual({ date: "2026-06-28", opp: "CLE", value: 7 }); // no over flag
  });
  it("include-lines keeps the full payload (line is revealed anyway)", () => {
    const [item] = buildExport([exportProp()], true).props;
    expect(item.line).toBe(6.5);
    expect((item.projection as Record<string, unknown>).prob_over).toBe(0.71);
  });
  it("blind export carries the matchup block (line-free by construction)", () => {
    const [item] = buildExport([exportProp()]).props;
    expect(item.matchup).toEqual({ lineup: { slot: 2, posted: true } });
  });
  it("export envelope carries the scorecard and keeps blind rules", () => {
    const sc = { decided: 14, working: ["platoon (avg CLV +0.5, 6 picks)"] };
    const env = buildExport([exportProp()], false, sc);
    expect(env.scorecard).toEqual(sc);
    expect(Array.isArray(env.props)).toBe(true);
    expect((env.props[0] as Record<string, unknown>).line).toBeUndefined();
  });
  it("scorecard null when absent", () => {
    expect(buildExport([exportProp()]).scorecard).toBeNull();
  });
});
