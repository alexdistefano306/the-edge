// Line Discrepancy tab (Feed 2 add-on): cross-book line disagreement, surfaced
// straight from edge/discrepancy.py's `compute_line_board` output (`line_board`
// on EvBoard, schema_version 3). Pure types + helpers only -- the matrix
// component (Task 4) renders these. No I/O, no React.
import { LEAGUE_ORDER } from "./evBoard";

export interface Outlier {
  book: string;                       // canonical lowercase key
  line: number;
  delta: number;                      // abs(line - consensus)
  kind: "bet" | "sharp_move";
  side: "over" | "under" | null;      // null when sharp_move
}

export interface LineDiscrepancy {
  league: string;
  player: string;
  prop_type: string;
  lines: Record<string, number>;      // { canonicalBook: line }
  consensus: number;
  agree: number;
  book_count: number;
  outliers: Outlier[];                // delta DESC
  top_delta: number;
  rel_delta: number;
}

// Column order for the matrix: sharps first (the "true" market), then the DFS
// apps whose lines get compared back to it.
export const BOOK_ORDER: string[] = [
  "pinnacle", "fanduel", "dk", "prizepicks", "underdog", "parlayplay", "rebet", "prophetx", "onyxodds",
];

export interface BookMeta {
  name: string;
  short: string;
  color: string;
}

// Fallback chip colors only (not logo artwork) -- brand-adjacent accents so the
// matrix reads at a glance even before real logos land.
export const BOOK_META: Record<string, BookMeta> = {
  pinnacle: { name: "Pinnacle", short: "PIN", color: "#dc2626" },
  fanduel: { name: "FanDuel", short: "FD", color: "#1e88e5" },
  dk: { name: "DraftKings", short: "DK", color: "#53d337" },
  prizepicks: { name: "PrizePicks", short: "PP", color: "#7c3aed" },
  underdog: { name: "Underdog", short: "UD", color: "#f59e0b" },
  parlayplay: { name: "ParlayPlay", short: "PLAY", color: "#ec4899" },
  rebet: { name: "Rebet", short: "RBT", color: "#06b6d4" },
  prophetx: { name: "ProphetX", short: "PX", color: "#6366f1" },
  onyxodds: { name: "OnyxOdds", short: "ONX", color: "#111827" },
};

export const UNKNOWN_BOOK: BookMeta = { name: "Unknown", short: "?", color: "#3f3f46" };

/** Display meta for any book key -- never crashes on a source not in BOOK_META. */
export function bookMeta(book: string): BookMeta {
  return BOOK_META[book] ?? UNKNOWN_BOOK;
}

/** Subset of BOOK_ORDER quoted by at least one entry, in BOOK_ORDER sequence
 * (hides columns no book on this slate quotes). Any book present in data but
 * absent from BOOK_ORDER is appended at the end, alphabetically, so a future
 * source still shows up instead of vanishing. */
export function booksInBoard(entries: LineDiscrepancy[]): string[] {
  const present = new Set<string>();
  for (const e of entries) {
    for (const book of Object.keys(e.lines)) present.add(book);
  }
  const known = BOOK_ORDER.filter((b) => present.has(b));
  const unknown = Array.from(present)
    .filter((b) => !BOOK_ORDER.includes(b))
    .sort((a, b) => a.localeCompare(b));
  return [...known, ...unknown];
}

/** Distinct leagues present, ordered the same way evBoard's leaguesPresent
 * does (mlb, wnba, tennis first, then alphabetical) -- reuses LEAGUE_ORDER so
 * the two feeds never disagree on league ordering. */
export function discLeagues(entries: LineDiscrepancy[]): string[] {
  const present = new Set(entries.map((e) => e.league));
  return Array.from(present).sort((a, b) => {
    const ia = LEAGUE_ORDER.indexOf(a), ib = LEAGUE_ORDER.indexOf(b);
    if (ia === -1 && ib === -1) return a.localeCompare(b);
    if (ia === -1) return 1;
    if (ib === -1) return -1;
    return ia - ib;
  });
}

/** The outlier to headline: the first actionable "bet" outlier if any, else
 * whatever the top (highest-delta) outlier is, else null. */
export function primaryOutlier(entry: LineDiscrepancy): Outlier | null {
  return entry.outliers.find((o) => o.kind === "bet") ?? entry.outliers[0] ?? null;
}

/** True iff `book` is one of this entry's outlier books -- the matrix paints
 * those cells amber to flag the off-market quote. */
export function isOutlierCell(entry: LineDiscrepancy, book: string): boolean {
  return entry.outliers.some((o) => o.book === book);
}

/** Trim a trailing .0 (16.5 -> "16.5", 2.0 -> "2"); keeps half-points.
 * Rounds to the nearest tenth first so float drift (16.500000000002) can't
 * leak a stray decimal into the UI. No existing format.ts helper does this --
 * fmtProb/fmtPct etc. are probability/percent formatters, not line values. */
export function fmtLine(n: number): string {
  return String(Math.round(n * 10) / 10);
}

export type PillTone = "over" | "under" | "sharp";

export interface DirectionPill {
  text: string;
  tone: PillTone;
}

/** Headline pill for an entry's primary outlier: a bet reads as an actionable
 * OVER/UNDER at the mispriced book; a sharp_move is informational only. */
export function directionPill(entry: LineDiscrepancy): DirectionPill | null {
  const outlier = primaryOutlier(entry);
  if (!outlier) return null;
  if (outlier.kind === "sharp_move") return { text: "SHARP MOVE", tone: "sharp" };
  const tone: PillTone = outlier.side === "under" ? "under" : "over";
  const verb = tone === "under" ? "UNDER" : "OVER";
  return { text: `${verb} ${fmtLine(outlier.line)} @ ${bookMeta(outlier.book).name}`, tone };
}

/** Tailwind classes for a PLAY pill by tone, matching the mockup:
 * under -> emerald (green, the value side), over -> rose (red), sharp -> amber.
 * Returned as one full class string so the mapping is asserted in one place. */
export function pillToneClass(tone: PillTone): string {
  switch (tone) {
    case "under":
      return "border-emerald-500/40 bg-emerald-500/15 text-emerald-300";
    case "over":
      return "border-rose-500/40 bg-rose-500/15 text-rose-300";
    case "sharp":
      return "border-amber-500/40 bg-amber-500/15 text-amber-300";
  }
}

export interface ClusterPoint {
  value: number;
  x: number;                          // normalized position across the value range
  role: "consensus" | "outlier" | "other";
  count: number;
}

/** Number-line strip data: unique line values (deduped across books) with how
 * many books hold each, normalized x position, and a role relative to
 * consensus. Sorted by value ascending. */
export function clusterPoints(entry: LineDiscrepancy): ClusterPoint[] {
  const counts = new Map<number, number>();
  for (const value of Object.values(entry.lines)) {
    counts.set(value, (counts.get(value) ?? 0) + 1);
  }
  const values = Array.from(counts.keys()).sort((a, b) => a - b);
  const min = values[0];
  const max = values[values.length - 1];
  return values.map((value) => {
    const x = min === max ? 0.5 : (value - min) / (max - min);
    const delta = Math.abs(value - entry.consensus);
    const role: ClusterPoint["role"] =
      value === entry.consensus ? "consensus" : delta >= 0.5 ? "outlier" : "other";
    return { value, x, role, count: counts.get(value)! };
  });
}
