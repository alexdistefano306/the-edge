import { describe, it, expect } from "vitest";
import { loadBoard, slimBoard } from "@/lib/board";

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
