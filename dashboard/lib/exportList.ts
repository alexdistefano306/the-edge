import type { Prop, Projection, RecentForm } from "./types";

/** Blind view of a projection: mu is the Step-1 anchor; prob_over/lean are computed
 * RELATIVE TO THE LINE and would let the skill reconstruct it. */
function blindProjection(p: Projection | null) {
  return p ? { mu: p.mu, variance_class: p.variance_class } : null;
}

/** Blind recent form: raw per-game values only. The over flags / over-rate are vs the
 * current line — with 15 flagged values the line is bracketed exactly. */
function blindRecentForm(rf: RecentForm | null) {
  if (!rf) return null;
  return {
    stat_key: rf.stat_key,
    games: rf.games.map(({ date, opp, value }) => ({ date, opp, value })),
    sample: rf.sample, l5_avg: rf.l5_avg, l15_avg: rf.l15_avg,
  };
}

/** The v3.3 packet envelope: the skill's scorecard rides at the top so every paste
 *  opens with its own track record, followed by the reasoning props. */
export interface ExportEnvelope {
  scorecard: Record<string, unknown> | null;
  props: Record<string, unknown>[];
}

/** Build the export packet for the v3.x skill. Lines are WITHHELD by default so the
 *  skill reasons blind (Step-0 methodology) — including every line-DERIVED field.
 *  includeLines is an explicit opt-in that ships the full payload. The scorecard is
 *  passed through verbatim (skill owns its schema) and is null when absent. */
export function buildExport(
  props: Prop[],
  includeLines = false,
  scorecard: Record<string, unknown> | null = null,
): ExportEnvelope {
  const mapped = props
    .filter((p) => p.projectable)
    .map((p) => {
      const item: Record<string, unknown> = {
        player: p.player,
        team: p.team,
        opponent: p.opponent,
        prop_type: p.prop_type,
        projection: includeLines ? p.projection : blindProjection(p.projection),
        recent_form: includeLines ? p.recent_form : blindRecentForm(p.recent_form),
        splits: p.splits,
        matchup: p.matchup,
        inputs: p.inputs,
        data_gaps: p.data_gaps,
      };
      if (includeLines) item.line = p.line;
      return item;
    });
  return { scorecard, props: mapped };
}
