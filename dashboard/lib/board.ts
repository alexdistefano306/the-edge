import type { Board, Edge, PlatformEdge, Prop } from "./types";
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

/** The edge block the dashboard should show as the HEADLINE for an entry: the
 *  calibrated edge (`cal_edge`) when it carries a priced side, otherwise the raw
 *  `edge`, with a `calibrated` flag so callers can mark the raw (uncalibrated) case.
 *
 *  Reuses the server-computed block wholesale — it must NOT be re-derived client-side,
 *  because when cal_p flips the lean the off-side breakeven only exists server-side.
 *  `side`/`my_p` are surfaced alongside `best` so the whole headline (side label,
 *  my-P, edge, breakeven, platform) stays internally consistent with the block shown.
 *  Returns null when neither block has a priced side. P(over) stays on the raw
 *  `projection.prob_over` — this only changes the betting-edge headline. */
export function displayEdge(entry: Prop): {
  best: { platform: string } & PlatformEdge;
  side: Edge["side"];
  my_p: number;
  calibrated: boolean;
} | null {
  const pick =
    entry.cal_edge?.best ? { block: entry.cal_edge, calibrated: true } :
    entry.edge?.best ? { block: entry.edge, calibrated: false } :
    null;
  if (!pick) return null;
  return { best: pick.block.best!, side: pick.block.side, my_p: pick.block.my_p,
           calibrated: pick.calibrated };
}

/** Drop non-projectable entries before shipping to the client. They're ~85% of the
 * board but carry only a skip_reason; serializing them into the HTML + RSC payload
 * cost ~1.3 MB/request. MetricStrip reads source_counts, so the funnel tiles survive. */
export function slimBoard(board: Board): Board {
  return { ...board, props: board.props.filter((p) => p.projectable) };
}
