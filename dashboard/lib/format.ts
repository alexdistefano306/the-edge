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
