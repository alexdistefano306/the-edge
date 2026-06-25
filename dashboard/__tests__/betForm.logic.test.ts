import { describe, it, expect } from "vitest";
import { legFromProp } from "@/lib/legFromProp";
import type { Prop } from "@/lib/types";

const prop = {
  id: "skubal-strikeouts-6.5-underdog", player: "Tarik Skubal", team: "Detroit Tigers", prop_type: "Strikeouts",
  line: 6.5, book: "Underdog",
  projection: { mu: 7.4, prob_over: 0.62, variance_class: "med", lean: "OVER" },
  edge: { my_p: 0.62, side: "over", best: { platform: "Underdog", breakeven: 0.53, edge: 0.09, source: "underdog_real", american: -137, multiplier: 1 }, by_platform: {} },
} as unknown as Prop;

describe("legFromProp", () => {
  it("maps a projectable prop's best side into a Leg", () => {
    const leg = legFromProp(prop);
    expect(leg).not.toBeNull();
    expect(leg!.player).toBe("Tarik Skubal");
    expect(leg!.team).toBe("Detroit Tigers");
    expect(leg!.side).toBe("over");
    expect(leg!.american).toBe(-137);
    expect(leg!.multiplier).toBe(1);
    expect(leg!.edge).toBeCloseTo(0.09, 4);
  });
  it("returns null for a prop with no edge", () => {
    expect(legFromProp({ ...prop, edge: null } as Prop)).toBeNull();
  });
});
