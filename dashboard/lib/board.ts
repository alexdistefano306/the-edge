import type { Board } from "./types";
import sample from "@/fixtures/sample_board.json";

/** Load the board: from Vercel Blob in prod (BOARD_BLOB_URL), else the committed fixture. */
export async function loadBoard(): Promise<Board> {
  const url = process.env.BOARD_BLOB_URL;
  if (url) {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) throw new Error(`board fetch failed: ${res.status}`);
    return (await res.json()) as Board;
  }
  return sample as unknown as Board;
}
