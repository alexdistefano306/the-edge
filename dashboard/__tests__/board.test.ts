import { describe, it, expect } from "vitest";
import { loadBoard } from "@/lib/board";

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
