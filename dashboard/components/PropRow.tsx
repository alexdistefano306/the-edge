import type { Prop } from "@/lib/types";
import { ConfidenceMeter } from "./ConfidenceMeter";
import { leanColor, signedEdge, fmtSigned, skipReasonLabel, fmtEdgePts, fmtPct, fmtAmerican } from "@/lib/format";

export function PropRow({ prop, selected, onSelect }:
  { prop: Prop; selected: boolean; onSelect: (id: string) => void }) {
  const p = prop.projection;
  return (
    <button
      onClick={() => onSelect(prop.id)}
      className={`flex w-full items-center gap-2 border-b border-line px-2.5 py-2 text-left hover:bg-bg ${selected ? "bg-bg" : ""}`}
    >
      <span className="w-5 text-right font-mono text-xs text-faint">{prop.rank ?? "·"}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[13px] font-medium text-zinc-100">{prop.player}</span>
        <span className="block truncate text-[10px] text-faint">{prop.team} · {prop.prop_type} {prop.line}</span>
      </span>
      {p ? (
        <>
          <ConfidenceMeter probOver={p.prob_over} lean={p.lean} className="hidden w-16 sm:block" />
          <span className={`w-12 text-right font-mono text-xs font-medium ${leanColor(p.lean)}`}>
            {fmtSigned(signedEdge(p.prob_over))}
          </span>
          <span
            className={`w-14 text-right font-mono text-xs ${
              prop.edge?.best ? (prop.edge.best.edge >= 0 ? "text-over" : "text-under") : "text-faint"
            }`}
            title={
              prop.edge?.best
                ? `edge ${fmtEdgePts(prop.edge.best.edge)} pts · breakeven ${fmtPct(prop.edge.best.breakeven)} · ${
                    // "<book>_real" = a real captured price (underdog_real, parlayplay_real, …);
                    // anything else is PrizePicks' assumed flat slip
                    prop.edge.best.source.endsWith("_real")
                      ? [fmtAmerican(prop.edge.best.american), prop.edge.best.multiplier ? `${prop.edge.best.multiplier}x` : null]
                          .filter(Boolean).join(" ") || "real price"
                      : "PP assumed"
                  } · ${prop.edge.best.platform}`
                : "no priced side"
            }
          >
            {prop.edge?.best ? fmtEdgePts(prop.edge.best.edge) : "—"}
          </span>
        </>
      ) : (
        <span className="text-[10px] text-faint">{skipReasonLabel(prop.skip_reason)}</span>
      )}
    </button>
  );
}
