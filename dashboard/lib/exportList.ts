import type { Prop } from "./types";

/** Build the reasoning list for the v3.0 skill. Lines are WITHHELD by default so
 *  the skill reasons blind (Step-0 methodology). includeLines is an explicit opt-in. */
export function buildExport(props: Prop[], includeLines = false): Record<string, unknown>[] {
  return props
    .filter((p) => p.projectable)
    .map((p) => {
      const item: Record<string, unknown> = {
        player: p.player,
        team: p.team,
        opponent: p.opponent,
        prop_type: p.prop_type,
        projection: p.projection,
        recent_form: p.recent_form,
        splits: p.splits,
        inputs: p.inputs,
        data_gaps: p.data_gaps,
      };
      if (includeLines) item.line = p.line;
      return item;
    });
}
