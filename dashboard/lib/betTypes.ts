export type Platform =
  | "PrizePicks" | "Underdog" | "Sleeper" | "ParlayPlay" | "Fliff" | "Rebet" | "Onyx";
export type PlayType = "Power" | "Flex";
export type SlipResult = "Pending" | "Win" | "Partial" | "Loss";
export type FeedTag = "reasoning" | "market-ev" | "live-ev";

export interface Leg {
  player: string;
  team?: string | null;   // for Build 2b auto-settle: resolves the game + player id
  prop_type: string;
  line: number;
  side: "over" | "under";
  american: number | null;
  multiplier: number;   // payout_multiplier (1.0 for flat PP legs)
  edge: number | null;
}

export interface Slip {
  id?: string;            // Airtable record id (absent before save)
  date: string;           // YYYY-MM-DD
  platform: Platform;
  play_type: PlayType;
  size: number;
  legs: Leg[];
  stake: number;
  multiplier: number;
  potential_payout: number;
  result: SlipResult;
  hits: number | null;
  actual_pl: number;
  settled_by: "auto" | "manual" | null;
  feed: FeedTag;
  notes?: string;
}
