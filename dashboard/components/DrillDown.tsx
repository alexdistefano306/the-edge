import type { ReactNode } from "react";
import type { Prop } from "@/lib/types";
import { RecentFormChart } from "./RecentFormChart";
import { leanColor, fmtProb, fmtPct } from "@/lib/format";

function Stat({ label, value, gap }: { label: string; value: ReactNode; gap?: boolean }) {
  return (
    <div>
      <div className="text-xs text-faint">{label}{gap && <span className="text-under"> · gap</span>}</div>
      <div className="font-mono text-sm text-zinc-100">{value}</div>
    </div>
  );
}

export function DrillDown({ prop }: { prop: Prop | null }) {
  if (!prop) {
    return <div className="rounded-lg border border-line p-6 text-sm text-faint">Select a prop to see what the model used.</div>;
  }
  if (!prop.projectable || !prop.projection) {
    return <div className="rounded-lg border border-line p-6 text-sm text-faint">{prop.player} — not rated. {prop.skip_reason}</div>;
  }
  const p = prop.projection;
  const rf = prop.recent_form;
  const inp = (prop.inputs ?? {}) as Record<string, unknown>;
  return (
    <div className="rounded-lg border border-line bg-panel p-5">
      <div className="mb-1 flex items-center justify-between">
        <h2 className="text-base font-medium text-zinc-100">{prop.player} · {prop.prop_type}</h2>
        <span className={`text-sm font-medium ${leanColor(p.lean)}`}>{p.lean} {fmtProb(p.prob_over)}</span>
      </div>
      <div className="mb-4 text-xs text-faint">{prop.team} vs {prop.opponent} · {String(inp.model ?? "")}</div>

      <div className="mb-4">
        <div className="mb-1 text-xs text-faint">
          Recent form vs line {prop.line}{rf?.over_rate_vs_current_line != null && <> · over {fmtPct(rf.over_rate_vs_current_line)} ({rf.over_count}/{rf.sample})</>}
        </div>
        <RecentFormChart form={rf} line={prop.line} />
      </div>

      <div className="grid grid-cols-3 gap-3">
        <Stat label="Projection (μ)" value={p.mu.toFixed(2)} />
        <Stat label="Variance" value={p.variance_class} />
        {"k_pct" in inp && <Stat label="K rate" value={fmtPct(inp.k_pct as number, 1)} />}
        {"expected_ip" in inp && <Stat label="Expected IP" value={String(inp.expected_ip)} />}
        {"per_pa_rate" in inp && <Stat label="Per-PA rate" value={String(inp.per_pa_rate)} />}
        {"park_factor" in inp && <Stat label="Park factor" value={String(inp.park_factor)} />}
        {"games_sampled" in inp && <Stat label="Games sampled" value={String(inp.games_sampled)} />}
        {prop.splits && <Stat label="Home / away avg" value={`${prop.splits.home.avg} / ${prop.splits.away.avg}`} />}
        <Stat label="Opponent" value={prop.opponent_context ? "see panel" : "—"} gap={!prop.opponent_context} />
        <Stat label="Weather" value={prop.conditions ? "see panel" : "—"} gap={!prop.conditions} />
      </div>

      <div className="mt-4 border-t border-line pt-3 text-xs text-faint">
        Line {prop.line} shown to you here, withheld from the export — the skill reasons blind.
      </div>
    </div>
  );
}
