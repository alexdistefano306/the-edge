import type { Board } from "./types";
import sample from "@/fixtures/sample_board.json";

export interface LoadedBoard {
  board: Board;
  live: boolean; // true = read from Blob, false = committed fixture fallback
}

/** Load the board: from Vercel Blob in prod (BOARD_BLOB_URL), else the committed
 *  fixture. Falls back to the fixture (loudly, via console) if the Blob read fails,
 *  so the site never errors just because tonight's board hasn't been published yet. */
export async function loadBoard(): Promise<LoadedBoard> {
  const url = process.env.BOARD_BLOB_URL;
  if (url) {
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (res.ok) return { board: (await res.json()) as Board, live: true };
      console.warn(`board fetch ${res.status} from ${url}; falling back to fixture`);
    } catch (e) {
      console.warn(`board fetch failed (${String(e)}); falling back to fixture`);
    }
  }
  return { board: sample as unknown as Board, live: false };
}
