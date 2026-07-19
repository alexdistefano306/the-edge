import type { Prop } from "@/lib/types";
import { RecentFormChart } from "./RecentFormChart";
import { StatTile } from "./StatTile";
import { displayEdge } from "@/lib/board";
import { leanColor, fmtSigned, signedEdge, fmtPct, fmtProb, fmtEdgePts, fmtAmerican } from "@/lib/format";

export function FeaturedProp({ prop }: { prop: Prop | null }) {
  if (!prop) {
    return <div className="rounded-lg border border-line bg-panel p-8 text-center text-sm text-faint">Select a prop to see the breakdown.</div>;
  }
  if (!prop.projectable || !prop.projection) {
    return <div className="rounded-lg border border-line bg-panel p-8 text-sm text-faint">{prop.player} — not rated ({prop.skip_reason}).</div>;
  }
  const p = prop.projection;
  const rf = prop.recent_form;
  const inp = (prop.inputs ?? {}) as Record<string, unknown>;
  const edge = signedEdge(p.prob_over);
  const de = displayEdge(prop);   // headline betting edge: calibrated where present, else raw
  return (
    <div className="rounded-lg border border-line bg-panel p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="text-[11px] uppercase tracking-wider text-faint">{prop.team} vs {prop.opponent}</div>
          <h2 className="truncate text-2xl font-medium text-zinc-100">{prop.player}</h2>
          <div className="text-sm text-muted">{prop.prop_type} · line {prop.line} · {prop.book}</div>
        </div>
        <div className="text-right">
          <div className={`font-mono text-3xl font-medium ${leanColor(p.lean)}`}>{fmtSigned(edge)}</div>
          <div className={`text-sm font-medium ${leanColor(p.lean)}`}>{p.lean}</div>
        </div>
      </div>

      <div className="my-4">
        <div className="mb-1 text-[11px] uppercase tracking-wider text-faint">
          Recent form vs line {prop.line}
          {rf?.over_rate_vs_current_line != null && <> · over {fmtPct(rf.over_rate_vs_current_line)} ({rf.over_count}/{rf.sample})</>}
        </div>
        <RecentFormChart form={rf} line={prop.line} />
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <StatTile label="Projected μ" value={p.mu.toFixed(2)} />
        <StatTile label="P(over)" value={fmtProb(p.prob_over)} accent={leanColor(p.lean)} />
        <StatTile label="L5 avg" value={rf?.l5_avg ?? "—"} />
        <StatTile label="L15 avg" value={rf?.l15_avg ?? "—"} />
        {"k_pct" in inp && <StatTile label="K rate" value={fmtPct(inp.k_pct as number, 1)} />}
        {"per_pa_rate" in inp && <StatTile label="Per-PA" value={String(inp.per_pa_rate)} />}
        {"expected_ip" in inp && <StatTile label="Exp. IP" value={String(inp.expected_ip)} />}
        {"games_sampled" in inp && <StatTile label="Games" value={String(inp.games_sampled)} />}
        <StatTile label="Variance" value={p.variance_class} />
        {prop.splits && <StatTile label="Home avg" value={prop.splits.home.avg} sub={`${prop.splits.home.games} g`} />}
        {prop.splits && <StatTile label="Away avg" value={prop.splits.away.avg} sub={`${prop.splits.away.games} g`} />}
        {"model" in inp && <StatTile label="Model" value={String(inp.model)} />}
      </div>

      {de && (
        <div className="mt-4 border-t border-line pt-3">
          <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-wider text-faint">
            <span>
              Betting edge · bet the {de.side === "over" ? "Over" : "Under"} · {de.best.platform}
              {de.best.source === "prizepicks_assumed" ? " (assumed slip rate)" : ""}
            </span>
            {!de.calibrated && (
              <span className="rounded px-1 text-[9px] normal-case tracking-normal text-faint ring-1 ring-line"
                    title="uncalibrated — raw model prob">raw</span>
            )}
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <StatTile
              label="Edge"
              value={fmtEdgePts(de.best.edge)}
              accent={de.best.edge >= 0 ? "text-over" : "text-under"}
              sub={de.calibrated ? "calibrated · my P − breakeven" : "raw · my P − breakeven"}
            />
            <StatTile label="My P (side)" value={fmtProb(de.my_p)} />
            <StatTile label="Breakeven" value={fmtPct(de.best.breakeven)} />
            {de.best.source === "underdog_real" ? (
              <StatTile label="Odds" value={fmtAmerican(de.best.american)} sub={`${de.best.multiplier}x mult`} />
            ) : (
              <StatTile label="Price" value="≈ -122" sub="optimal PP slip" />
            )}
          </div>
          <div className="mt-2 text-[11px] text-faint">
            Bet only when edge is positive. {de.calibrated
              ? "Calibrated from graded picks (learned P over)."
              : "Model-estimated until the grading loop calibrates it."}
          </div>
        </div>
      )}

      <div className="mt-4 border-t border-line pt-3 text-[11px] text-faint">
        Line {prop.line} shown here, withheld from the export — the skill reasons blind.
      </div>
    </div>
  );
}
