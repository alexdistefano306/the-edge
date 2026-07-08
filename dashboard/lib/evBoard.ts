// Feed 2 (Market EV) board: pure market math, no model/skill values anywhere.
// Loaded from Blob (EV_BLOB_URL); null = honest emptiness, never a fixture.

export interface EvRow {
  player: string; prop_type: string; line: number;
  side: "over" | "under" | null;
  dfs_platform: string | null;
  dfs_breakeven: number | null;
  consensus_p: number | null;      // probability of `side` (side-consistent)
  market_edge: number | null;      // consensus_p - dfs_breakeven
  books: string[];
  line_match: boolean;
  book_line: number | null;
}

export interface EvBoard {
  schema_version: number;
  generated_at: string;
  sources: Record<string, { ok: boolean; fetched_at?: string; props?: number; error?: string }>;
  unmatched_count: number;
  props: EvRow[];
}

export const EV_HIGHLIGHT = 0.03;   // >= +3.0 pts gets the highlight row treatment

export async function loadEvBoard(): Promise<EvBoard | null> {
  const url = process.env.EV_BLOB_URL;
  if (!url) return null;
  try {
    const res = await fetch(url, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as EvBoard;
  } catch {
    return null;
  }
}

/** Slip win probability = product of the legs' side-consistent consensus probs.
 * Market math end to end — independence assumed, same-game correlation is the
 * user's call at these sizes. */
export function evSlipProb(rows: EvRow[]): number {
  return rows.reduce((acc, r) => acc * (r.consensus_p ?? 0), 1);
}

export function samePlatform(rows: EvRow[]): boolean {
  return new Set(rows.map((r) => r.dfs_platform)).size <= 1;
}
