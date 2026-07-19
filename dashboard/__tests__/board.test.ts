import { describe, it, expect } from "vitest";
import { displayEdge, loadBoard, slimBoard } from "@/lib/board";
import type { Edge, Prop } from "@/lib/types";

describe("loadBoard", () => {
  it("falls back to the fixture (live=false) when BOARD_BLOB_URL is unset", async () => {
    delete process.env.BOARD_BLOB_URL;
    const { board, live } = await loadBoard();
    expect(live).toBe(false);
    expect(board.schema_version).toBe(2);
    expect(board.props.length).toBe(3);
    expect(board.props[0].projection?.lean).toBe("OVER");
  });
});

describe("displayEdge", () => {
  const mkEdge = (edge: number, side: "over" | "under" = "over", my_p = 0.6): Edge => ({
    my_p, side,
    best: { platform: "PrizePicks", breakeven: 0.5493, edge,
            source: "prizepicks_assumed", american: null, multiplier: 1 },
    by_platform: {},
  });
  const mkProp = (edge?: Edge | null, cal_edge?: Edge | null): Prop =>
    ({ edge, cal_edge } as unknown as Prop);

  it("returns the calibrated edge (calibrated:true) when cal_edge has a priced side", () => {
    const cal = mkEdge(0.06, "over", 0.58);
    const de = displayEdge(mkProp(mkEdge(0.15, "over", 0.70), cal));
    expect(de).not.toBeNull();
    expect(de!.calibrated).toBe(true);
    expect(de!.best).toBe(cal.best);        // calibrated block wins the headline
    expect(de!.best.edge).toBe(0.06);
    expect(de!.side).toBe("over");
    expect(de!.my_p).toBe(0.58);
  });

  it("falls back to the raw edge (calibrated:false) when there is no cal_edge", () => {
    const raw = mkEdge(0.15, "under", 0.72);
    const de = displayEdge(mkProp(raw, null));
    expect(de!.calibrated).toBe(false);
    expect(de!.best).toBe(raw.best);
    expect(de!.side).toBe("under");
    expect(de!.my_p).toBe(0.72);
  });

  it("falls back to raw when cal_edge exists but has no priced side (best null)", () => {
    const calNoPrice = { my_p: 0.55, side: "over", best: null, by_platform: {} } as Edge;
    const raw = mkEdge(0.15);
    const de = displayEdge(mkProp(raw, calNoPrice));
    expect(de!.calibrated).toBe(false);
    expect(de!.best).toBe(raw.best);
  });

  it("returns null when neither block has a priced side", () => {
    expect(displayEdge(mkProp(null, null))).toBeNull();
    const noPrice = { my_p: 0.5, side: "over", best: null, by_platform: {} } as Edge;
    expect(displayEdge(mkProp(noPrice, noPrice))).toBeNull();
  });
});

describe("slimBoard", () => {
  it("slimBoard drops non-projectable props but keeps the envelope and counts", () => {
    const board = {
      schema_version: 2, generated_at: "t", season: 2026, slate: {},
      source_counts: { merged_deduped: 3, projectable: 1, in_focus: 1 },
      props: [
        { id: "a", projectable: true } as never,
        { id: "b", projectable: false } as never,
        { id: "c", projectable: false } as never,
      ],
    };
    const slim = slimBoard(board as never);
    expect(slim.props.map((p) => p.id)).toEqual(["a"]);
    expect(slim.source_counts.merged_deduped).toBe(3);   // tiles still show the full funnel
  });
});
