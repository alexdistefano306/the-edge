import type { Prop } from "@/lib/types";
import { ConfidenceMeter } from "./ConfidenceMeter";
import { leanColor, fmtProb, skipReasonLabel } from "@/lib/format";

export function PropRow({ prop, selected, onSelect }:
  { prop: Prop; selected: boolean; onSelect: (id: string) => void }) {
  const p = prop.projection;
  return (
    <button
      onClick={() => onSelect(prop.id)}
      className={`flex w-full items-center gap-4 border-b border-line px-3 py-3 text-left hover:bg-panel ${selected ? "bg-panel" : ""}`}
    >
      <span className="w-6 text-right font-mono text-sm text-faint">{prop.rank ?? "·"}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium text-zinc-100">{prop.player}</span>
        <span className="block text-xs text-faint">
          {prop.team} vs {prop.opponent} · {prop.book} · {prop.prop_type} {prop.line}
        </span>
      </span>
      {p ? (
        <>
          <ConfidenceMeter probOver={p.prob_over} lean={p.lean} />
          <span className={`w-12 text-right text-xs font-medium ${leanColor(p.lean)}`}>{p.lean}</span>
          <span className="w-9 text-right font-mono text-sm text-zinc-100">{fmtProb(p.prob_over)}</span>
        </>
      ) : (
        <span className="text-xs text-faint">{skipReasonLabel(prop.skip_reason)}</span>
      )}
    </button>
  );
}
