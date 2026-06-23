import type { Board } from "@/lib/types";
import { StatTile } from "./StatTile";

export function MetricStrip({ board }: { board: Board }) {
  const focus = board.props.filter((p) => p.in_focus);
  const overs = focus.filter((p) => p.projection?.lean === "OVER").length;
  const unders = focus.filter((p) => p.projection?.lean === "UNDER").length;
  const c = board.source_counts;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      <StatTile label="Sourced" value={(c.merged_deduped ?? board.props.length).toLocaleString()} />
      <StatTile label="Rated" value={(c.projectable ?? 0).toLocaleString()} />
      <StatTile label="In focus" value={(c.in_focus ?? focus.length).toLocaleString()} />
      <StatTile label="Over leans" value={overs} accent="text-over" />
      <StatTile label="Under leans" value={unders} accent="text-under" />
    </div>
  );
}
