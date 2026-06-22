import { describe, it, expect } from "vitest";
import { buildExport } from "@/lib/exportList";
import type { Prop } from "@/lib/types";

const rated: Prop = {
  id: "a", player: "Alpha", player_id: 1, team: "NYY", opponent: "BOS", venue: "x",
  prop_type: "Hits", line: 1.5, book: "UD", projectable: true, in_focus: true, rank: 1, prerank_score: 0.3,
  projection: { mu: 1.8, prob_over: 0.82, variance_class: "stable", lean: "OVER" },
  inputs: { model: "hitter_per_pa" }, recent_form: null, splits: null,
  opponent_context: null, conditions: null, line_history: [], data_gaps: [], skip_reason: null,
};
const unrated: Prop = { ...rated, id: "b", projectable: false, projection: null, skip_reason: "no_projector" };

describe("buildExport", () => {
  it("includes only rated props and WITHHOLDS the line by default", () => {
    const out = buildExport([rated, unrated]);
    expect(out.length).toBe(1);
    expect(out[0].player).toBe("Alpha");
    expect("line" in out[0]).toBe(false);
    expect((out[0].projection as { lean: string }).lean).toBe("OVER");
  });
  it("includes the line only when explicitly opted in", () => {
    const out = buildExport([rated], true);
    expect(out[0].line).toBe(1.5);
  });
});
