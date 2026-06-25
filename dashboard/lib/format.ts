import type { Lean } from "./types";

export function leanColor(lean: Lean): string {
  if (lean === "OVER") return "text-over";
  if (lean === "UNDER") return "text-under";
  return "text-faint";
}

export function fmtProb(p: number | null | undefined): string {
  if (p == null) return "—";
  return p.toFixed(2).replace(/^0(?=\.)/, "");
}

export function fmtPct(p: number | null | undefined, digits = 0): string {
  if (p == null) return "—";
  return `${(p * 100).toFixed(digits)}%`;
}

/** Coin-flip-relative edge: 0.5 -> 0, 0.88 -> +76, 0.08 -> -84. */
export function signedEdge(probOver: number | null | undefined): number | null {
  if (probOver == null) return null;
  return Math.round((probOver - 0.5) * 200);
}

export function fmtSigned(n: number | null): string {
  if (n == null) return "—";
  return `${n > 0 ? "+" : ""}${n}%`;
}

const SKIP: Record<string, string> = {
  player_id_unresolved: "No MLB StatsAPI match",
  no_projector: "No model for this prop yet",
  insufficient_history: "Not enough game history",
  not_projectable: "Not modeled — grading only",
};

export function skipReasonLabel(code: string | null): string {
  if (!code) return "";
  return SKIP[code] ?? code;
}

/** Betting edge in points: 0.0855 -> "+8.6", -0.031 -> "-3.1", null -> "—". */
export function fmtEdgePts(edge: number | null | undefined): string {
  if (edge == null) return "—";
  const pts = edge * 100;
  return `${pts >= 0 ? "+" : ""}${pts.toFixed(1)}`;
}

/** American odds, always signed: -157 -> "-157", 115 -> "+115", null -> "—". */
export function fmtAmerican(american: number | null | undefined): string {
  if (american == null) return "—";
  return `${american > 0 ? "+" : ""}${american}`;
}

/** USD money: 130 -> "$130.00", -20 -> "-$20.00", null -> "—". */
export function fmtMoney(n: number | null): string {
  if (n === null || n === undefined) return "—";
  const sign = n < 0 ? "-" : "";
  return `${sign}$${Math.abs(n).toFixed(2)}`;
}

/** Signed money for P/L: 35 -> "+$35.00", -20 -> "-$20.00", 0 -> "+$0.00". */
export function fmtSignedMoney(n: number | null): string {
  if (n === null || n === undefined) return "—";
  return (n >= 0 ? "+" : "-") + `$${Math.abs(n).toFixed(2)}`;
}

/** Signed ROI percent: 0.5833 -> "+58.3%", -0.1 -> "-10.0%", null -> "—". */
export function fmtRoi(r: number | null): string {
  if (r === null || r === undefined) return "—";
  return (r >= 0 ? "+" : "-") + `${Math.abs(r * 100).toFixed(1)}%`;
}
