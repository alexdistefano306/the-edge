import { describe, it, expect } from "vitest";
import { filterProps, sortProps, EMPTY_FILTERS } from "@/lib/filters";
import type { Prop } from "@/lib/types";

const P = (over: number | null, extra: Partial<Prop>): Prop => ({
  id: extra.id ?? "x", player: extra.player ?? "P", player_id: 1, team: extra.team ?? "NYY",
  opponent: "BOS", venue: null, prop_type: extra.prop_type ?? "Hits", line: 1.5, book: extra.book ?? "UD",
  projectable: over != null, in_focus: false, rank: extra.rank ?? null, prerank_score: null,
  projection: over == null ? null : { mu: 1, prob_over: over, variance_class: "stable", lean: "OVER", cal_p: null },
  inputs: null, recent_form: null, splits: null, opponent_context: null, conditions: null,
  matchup: null, line_history: [], data_gaps: [], skip_reason: over == null ? "no_projector" : null,
});

const PROPS: Prop[] = [
  P(0.80, { id: "a", player: "Alpha", book: "UD", prop_type: "Strikeouts", rank: 1 }),
  P(0.60, { id: "b", player: "Bravo", book: "PP", prop_type: "Hits", rank: 2 }),
  P(null, { id: "c", player: "Charlie", book: "PP", prop_type: "Home Runs" }),
];

describe("filterProps", () => {
  it("filters by book, prop type, query, and rated-only", () => {
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, book: "PP" }).map((p) => p.id)).toEqual(["b", "c"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, propType: "Hits" }).map((p) => p.id)).toEqual(["b"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, query: "alp" }).map((p) => p.id)).toEqual(["a"]);
    expect(filterProps(PROPS, { ...EMPTY_FILTERS, ratedOnly: true }).map((p) => p.id)).toEqual(["a", "b"]);
  });
});

describe("sortProps", () => {
  it("sorts by rank, then by prob_over desc with unrated last", () => {
    expect(sortProps(PROPS, "rank").map((p) => p.id)).toEqual(["a", "b", "c"]);
    expect(sortProps(PROPS, "prob_over").map((p) => p.id)).toEqual(["a", "b", "c"]);
  });
});
