export type Lean = "OVER" | "UNDER" | "lean";

export interface Projection {
  mu: number;
  prob_over: number;
  variance_class: string;
  lean: Lean;
  cal_p: number | null;   // learned calibrated P(over); null when uncalibrated (fail-soft)
}

export interface FormGame { date: string | null; opp: string; value: number; over: boolean; }

export interface RecentForm {
  stat_key: string;
  games: FormGame[];
  sample: number;
  over_count: number;
  over_rate_vs_current_line: number | null;
  l5_avg: number;
  l15_avg: number;
}

export interface SplitSide { games: number; avg: number; }
export interface Splits { home: SplitSide; away: SplitSide; }

export interface PlatformEdge {
  breakeven: number;
  edge: number;
  // "<book>_real" = a real captured price (underdog_real, parlayplay_real, rebet_real, …);
  // "prizepicks_assumed" = PP's assumed flat slip. Registry apps make this open-ended.
  source: string;
  american: number | null;
  multiplier: number | null;
}

export interface Edge {
  my_p: number;
  side: "over" | "under";
  best: ({ platform: string } & PlatformEdge) | null;
  by_platform: Record<string, PlatformEdge>;
}

export interface Prop {
  id: string;
  player: string;
  player_id: number | null;
  team: string | null;
  opponent: string | null;
  venue: string | null;
  prop_type: string;
  line: number;
  book: string | null;
  projectable: boolean;
  in_focus: boolean;
  rank: number | null;
  prerank_score: number | null;
  projection: Projection | null;
  inputs: Record<string, unknown> | null;
  recent_form: RecentForm | null;
  splits: Splits | null;
  opponent_context: unknown | null;
  conditions: unknown | null;
  matchup: unknown | null;      // platoon/lineup/workload/bullpen context (line-free)
  line_history: unknown[];
  data_gaps: string[];
  skip_reason: string | null;
  edge?: Edge | null;
  // Calibrated betting edge: edge_block(prop, cal_p) computed server-side with the
  // UNCLAMPED calibrated prob. Null on uncalibrated leagues (e.g. WNBA) and skipped
  // entries. The dashboard shows this as the headline edge where present (see
  // displayEdge in lib/board.ts); bets still settle on the raw `edge`.
  cal_edge?: Edge | null;
}

export interface Board {
  schema_version: number;
  generated_at: string;
  season: number;
  slate: Record<string, unknown>;
  source_counts: Record<string, number>;
  props: Prop[];
}
