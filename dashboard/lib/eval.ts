import type { SkillPick } from "./airtableServer";

export const REVIEW_SAMPLE = 25;

export interface EvalGroup { decided: number; wins: number; hitRate: number; avgClv: number | null; }

export interface EvalSummary {
  totalPicks: number; decided: number; hitRate: number;
  byConfidence: Record<string, EvalGroup>;
  byEdgeType: Record<string, EvalGroup>;
  byFactor: Record<string, EvalGroup>;
  byPropType: Record<string, EvalGroup>;
  skillModel: { compared: number; agreeRate: number; disagreements: number;
                skillRightOnDisagree: number } | null;
  baselineCorrectRate: number | null;
  blindMae: number | null; blindMaeCount: number;
  completeness: { pct: number; total: number; missing: Record<string, number> } | null;
  currentVersion: string | null; decidedCurrentVersion: number; reviewDue: boolean;
  smallSample: boolean;
}

const isDecided = (p: SkillPick) => p.result === "Win" || p.result === "Loss";

function group(picks: SkillPick[]): EvalGroup {
  const decided = picks.filter(isDecided);
  const wins = decided.filter((p) => p.result === "Win").length;
  const clvs = decided.filter((p) => p.clv != null).map((p) => p.clv as number);
  return {
    decided: decided.length, wins,
    hitRate: decided.length ? wins / decided.length : 0,
    avgClv: clvs.length ? clvs.reduce((a, b) => a + b, 0) / clvs.length : null,
  };
}

function sliceBy(picks: SkillPick[], keysOf: (p: SkillPick) => string[]): Record<string, EvalGroup> {
  const out: Record<string, EvalGroup> = {};
  const keys = new Set(picks.flatMap(keysOf));
  for (const k of keys) out[k] = group(picks.filter((p) => keysOf(p).includes(k)));
  return out;
}

/** The April v2.x rows predate the v3 workflow (different sports, no provenance
 * contract) — they'd pollute calibration and completeness forever. History stays in
 * Airtable; the Eval math sees v3+ only. */
export const isV3Pick = (p: SkillPick) =>
  p.model_version != null && p.model_version.startsWith("v3");

/** The learning loop's read surface. Decided = Win/Loss (Push excluded, matching
 * edge/calibrate.py). Completeness covers v3.1+ picks only — earlier picks predate the
 * provenance contract and would read as missing forever. (String version compare; fine
 * until a hypothetical v3.10.) */
export function summarizeEval(allPicks: SkillPick[]): EvalSummary {
  const picks = allPicks.filter(isV3Pick);
  const decided = picks.filter(isDecided);
  const wins = decided.filter((p) => p.result === "Win").length;

  const modelable = decided.filter((p) => p.model_p_over != null);
  const agrees = modelable.filter(
    (p) => (p.model_p_over as number) >= 0.5 === (p.direction === "over"));
  const disagrees = modelable.filter(
    (p) => (p.model_p_over as number) >= 0.5 !== (p.direction === "over"));

  const baselined = decided.filter((p) => p.baseline_lean != null);
  const baselineRight = baselined.filter((p) => {
    const winningSide = p.result === "Win" ? p.direction : p.direction === "over" ? "under" : "over";
    return (p.baseline_lean as string).toLowerCase() === winningSide;
  });

  const blind = decided.filter((p) => p.blind_projection != null && p.actual_value != null);
  const blindMae = blind.length
    ? blind.reduce((a, p) => a + Math.abs((p.blind_projection as number) - (p.actual_value as number)), 0) / blind.length
    : null;

  const v31 = picks.filter((p) => p.model_version != null && p.model_version >= "v3.1");
  const missing: Record<string, number> = {
    "Edge Type": v31.filter((p) => p.edge_type == null).length,
    "Key Factors": v31.filter((p) => p.key_factors.length === 0).length,
    "Blind Projection": v31.filter((p) => p.blind_projection == null).length,
  };
  const missingTotal = Object.values(missing).reduce((a, b) => a + b, 0);

  const versioned = picks.filter((p) => p.model_version != null);
  const currentVersion = versioned.length
    ? versioned.reduce((a, b) => (a.game_date >= b.game_date ? a : b)).model_version
    : null;
  const decidedCurrentVersion = currentVersion
    ? decided.filter((p) => p.model_version === currentVersion).length : 0;

  return {
    totalPicks: picks.length,
    decided: decided.length,
    hitRate: decided.length ? wins / decided.length : 0,
    byConfidence: sliceBy(picks, (p) => (p.confidence != null ? [`${Math.floor(p.confidence / 10) * 10}s`] : [])),
    byEdgeType: sliceBy(picks, (p) => (p.edge_type ? [p.edge_type] : [])),
    byFactor: sliceBy(picks, (p) => p.key_factors),
    byPropType: sliceBy(picks, (p) => [p.prop_type]),
    skillModel: modelable.length ? {
      compared: modelable.length,
      agreeRate: agrees.length / modelable.length,
      disagreements: disagrees.length,
      skillRightOnDisagree: disagrees.filter((p) => p.result === "Win").length,
    } : null,
    baselineCorrectRate: baselined.length ? baselineRight.length / baselined.length : null,
    blindMae, blindMaeCount: blind.length,
    completeness: v31.length
      ? { pct: 1 - missingTotal / (v31.length * 3), total: v31.length, missing } : null,
    currentVersion, decidedCurrentVersion,
    reviewDue: decidedCurrentVersion >= REVIEW_SAMPLE,
    smallSample: decided.length < REVIEW_SAMPLE,
  };
}
