// Feed 2 (Market EV) board: pure market math, no model/skill values anywhere.
// Loaded from Blob (EV_BLOB_URL); null = honest emptiness, never a fixture.
import type { LineDiscrepancy } from "./discrepancy";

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
  league?: string;                 // registry key ("mlb"/"wnba"/"tennis"); absent on pre-v2 boards
  line_gap?: boolean;              // true = consensus translated across a line gap (edge.lines); actionable, higher bar
  translation?: string;            // translate_p_over method name ("two-point-normal"/"one-point-normal"/"poisson")
  discrepancy?: boolean;           // true = wide line-gap translation beyond the trusted window, shrunk toward breakeven; visible but held to the line-gap bar
  gap?: number;                    // raw |DFS line − nearest book line| for a discrepancy row
  gap_sigma?: number;              // that gap measured in translation sigmas (bigger = less trust, more shrinkage)
  one_sided?: boolean;             // consensus came from one side's price + measured overround, not a two-sided devig
  anchor_tier?: "anchor_app" | "soft"; // absent = sharp (two-sided sportsbook consensus); anchor_app/soft = DFS-app-anchored (edge.anchor) — higher trust bar
}

export interface EvBoard {
  schema_version: number;          // 1 = MLB-only single-league boards; 2 = multi-league; 3 = adds line_board; all load fine
  generated_at: string;
  sources: Record<string, {
    ok: boolean; fetched_at?: string; props?: number; error?: string;
    leagues?: Record<string, { ok: boolean; props?: number; error?: string }>;
  }>;
  unmatched_count: number;
  props: EvRow[];
  line_board?: LineDiscrepancy[];   // schema_version 3+; cross-book line disagreement (edge/discrepancy.py)
}

// Chip/sort order for known leagues; anything else (future registry adds) falls
// back to alphabetical after these so the UI never needs a code change to cope.
export const LEAGUE_ORDER = ["mlb", "wnba", "tennis", "nfl", "nba", "nhl"];

/** Rows from pre-multi-sport boards have no `league` — they were always MLB. */
export function rowLeague(r: EvRow): string {
  return r.league ?? "mlb";
}

/** Distinct leagues present in a props list, in LEAGUE_ORDER (unknowns alphabetical, last). */
export function leaguesPresent(rows: EvRow[]): string[] {
  const present = new Set(rows.map(rowLeague));
  return Array.from(present).sort((a, b) => {
    const ia = LEAGUE_ORDER.indexOf(a), ib = LEAGUE_ORDER.indexOf(b);
    if (ia === -1 && ib === -1) return a.localeCompare(b);
    if (ia === -1) return 1;
    if (ib === -1) return -1;
    return ia - ib;
  });
}

export const EV_HIGHLIGHT = 0.03;         // >= +3.0 pts gets the highlight row treatment
export const LINE_GAP_HIGHLIGHT = 0.05;   // line_gap edges are model-translated, not market-read — higher bar (mirrors edge.ev.LINE_GAP_HIGHLIGHT)

// Per-tier highlight floors (mirrors edge.ev.TIER_HIGHLIGHT): sharp rows (no anchor_tier,
// two-sided sportsbook consensus) clear at EV_HIGHLIGHT; anchor_app/soft rows are DFS-app-anchored
// (edge.anchor), less trustworthy than a straight market read, so they need a bigger edge.
export const TIER_HIGHLIGHT: Record<string, number> = { sharp: EV_HIGHLIGHT, anchor_app: 0.04, soft: LINE_GAP_HIGHLIGHT };

/** General highlight rule: line_gap keeps its own (higher) floor regardless of tier;
 * otherwise the row's anchor_tier (absent = sharp) picks its floor from TIER_HIGHLIGHT. */
export function isHighlighted(row: { market_edge?: number | null; anchor_tier?: string; line_gap?: boolean }): boolean {
  if (row.market_edge == null) return false;
  const floor = row.line_gap ? LINE_GAP_HIGHLIGHT : TIER_HIGHLIGHT[row.anchor_tier ?? "sharp"] ?? EV_HIGHLIGHT;
  return row.market_edge >= floor;
}

/** Muted text badge for non-sharp rows: null (no badge) for sharp rows. */
export function tierLabel(row: { anchor_tier?: string }): string | null {
  if (row.anchor_tier === "anchor_app") return "APP";
  if (row.anchor_tier === "soft") return "SOFT";
  return null;
}

// league prefix guards same-name players across leagues (e.g. two "J. Smith"s) from
// colliding; line_gap suffix keeps a translated row distinct from a same-shaped
// exact-match row — ev_rows never emits both for one dfs prop today, but the key
// shouldn't depend on that staying true.
export function rowKey(r: EvRow): string {
  return `${rowLeague(r)}|${r.player}|${r.prop_type}|${r.line}|${r.side}|${r.line_gap ? "gap" : "std"}`;
}

/** Actionable rows: exact line match or a translated line-gap row — both carry a
 * usable consensus_p/side for the slip. */
export function isEdgedRow(r: EvRow): boolean {
  return r.line_match || !!r.line_gap;
}

/** Best-bet ranking score — how far a row's edge clears ITS OWN trust bar, so the
 * board orders by bet quality, not raw edge. Same-tier rows therefore sort by edge
 * (score = edge − a constant floor), while a shakier tier is discounted: a
 * two-sided sharp read outranks an anchor/soft/translated row of equal edge. Wide
 * line-gap discrepancies (already shrunk toward breakeven in edge.lines) take a
 * further penalty scaled by how many sigmas past the trusted window they sit;
 * one-sided (vig-estimated) rows a small flat one. Null-edge rows sink to the
 * bottom. Mirrors the tier floors in isHighlighted so "ranked" and "highlighted"
 * agree on what a good bet is. */
export function bestBetScore(r: EvRow): number {
  if (r.market_edge == null) return -Infinity;
  const floor = r.line_gap ? LINE_GAP_HIGHLIGHT : (TIER_HIGHLIGHT[r.anchor_tier ?? "sharp"] ?? EV_HIGHLIGHT);
  let score = r.market_edge - floor;
  if (r.discrepancy && r.gap_sigma) score -= 0.02 * Math.max(0, r.gap_sigma - 1);
  if (r.one_sided) score -= 0.01;
  return score;
}

/** Actionable rows, ordered best bet → worst by bestBetScore (stable within ties). */
export function rankEdged(rows: EvRow[]): EvRow[] {
  return rows.filter(isEdgedRow)
    .map((r, i) => [r, i] as const)
    .sort((a, b) => (bestBetScore(b[0]) - bestBetScore(a[0])) || (a[1] - b[1]))
    .map(([r]) => r);
}

/** Informational only: no book prices this line and no translation was attempted
 * (or it failed) — no side, no edge, no place in the slip. */
export function isNearMissRow(r: EvRow): boolean {
  return !r.line_match && !r.line_gap;
}

/** Highlight bar is higher for line_gap rows — a translated edge earns less trust
 * than one read straight off the market. Kept as a thin EvRow-typed alias of
 * isHighlighted for existing callers/tests; anchor-tier rows go through isHighlighted directly. */
export function isHotRow(r: EvRow): boolean {
  return isHighlighted(r);
}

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
