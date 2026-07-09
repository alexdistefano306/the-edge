// Feed 3's local board. The engine rewrites live_board.json every ~12s; anything
// older than 60s means the engine stopped — show offline, not zombie data.
export interface LiveAlert {
  player: string; prop_type: string; line: number; side: string;
  consensus_p: number | null; dfs_breakeven: number | null; market_edge: number | null;
  books: string[]; opened_at: string; closed_at?: string; context?: string | null;
}
export interface LiveGame {
  game_pk: number | null; inning: number | null; half: string | null; outs: number | null;
  batter: string | null; pitcher: string | null; pitcher_pitch_count: number | null;
}
export interface LiveBoardData {
  generated_at: string; tick_seconds: number;
  sources: Record<string, { ok: boolean; error?: string; at: string }>;
  games: LiveGame[]; alerts: LiveAlert[]; closed_recent: LiveAlert[];
  summary: { snapshots: number; alerts_opened: number; alerts_closed: number };
}

export function isFresh(generatedAt: string, now: string, maxMs = 60_000): boolean {
  const age = new Date(now).getTime() - new Date(generatedAt).getTime();
  return !Number.isNaN(age) && age >= 0 && age <= maxMs;
}
