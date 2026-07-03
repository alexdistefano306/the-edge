import type { SkillPick } from "./airtableServer";

export interface ClvGroup { scored: number; avgClv: number; beatRate: number; }

export interface ClvSummary {
  scored: number; avgClv: number;
  beat: number; matched: number; behind: number;
  bet: ClvGroup | null;       // STRONG BET + BET
  noBet: ClvGroup | null;     // NO BET
  byPropType: Record<string, ClvGroup>;
}

function group(picks: SkillPick[]): ClvGroup | null {
  const scored = picks.filter((p) => p.clv != null);
  if (scored.length === 0) return null;
  const sum = scored.reduce((a, p) => a + (p.clv as number), 0);
  const beat = scored.filter((p) => (p.clv as number) > 0).length;
  return { scored: scored.length, avgClv: sum / scored.length, beatRate: beat / scored.length };
}

/** Summarize closing-line value across picks. CLV 0 is "matched the close" (scored);
 * null is "not scored yet" (excluded everywhere). The bet/noBet split is the
 * selectivity check: BET picks beating the close while NO-BETs don't is direct
 * evidence the skill's discrimination is real. */
export function summarizeClv(picks: SkillPick[]): ClvSummary {
  const scored = picks.filter((p) => p.clv != null);
  const sum = scored.reduce((a, p) => a + (p.clv as number), 0);
  const byPropType: Record<string, ClvGroup> = {};
  for (const prop of new Set(scored.map((p) => p.prop_type))) {
    const g = group(scored.filter((p) => p.prop_type === prop));
    if (g) byPropType[prop] = g;
  }
  return {
    scored: scored.length,
    avgClv: scored.length ? sum / scored.length : 0,
    beat: scored.filter((p) => (p.clv as number) > 0).length,
    matched: scored.filter((p) => p.clv === 0).length,
    behind: scored.filter((p) => (p.clv as number) < 0).length,
    bet: group(picks.filter((p) => p.bet_status != null && !p.bet_status.toUpperCase().includes("NO"))),
    noBet: group(picks.filter((p) => p.bet_status != null && p.bet_status.toUpperCase().includes("NO"))),
    byPropType,
  };
}
