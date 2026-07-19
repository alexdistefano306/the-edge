import type { Prop } from "@/lib/types";
import { ConfidenceMeter } from "./ConfidenceMeter";
import { displayEdge } from "@/lib/board";
import { leanColor, signedEdge, fmtSigned, skipReasonLabel, fmtEdgePts, fmtPct, fmtAmerican } from "@/lib/format";

export function PropRow({ prop, selected, onSelect }:
  { prop: Prop; selected: boolean; onSelect: (id: string) => void }) {
  const p = prop.projection;
  const de = displayEdge(prop);   // headline edge: calibrated where present, else raw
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
              de ? (de.best.edge >= 0 ? "text-over" : "text-under") : "text-faint"
            }`}
            title={
              de
                ? `${de.calibrated ? "calibrated edge" : "raw (uncalibrated) edge"} ${fmtEdgePts(de.best.edge)} pts · breakeven ${fmtPct(de.best.breakeven)} · ${
                    // "<book>_real" = a real captured price (underdog_real, parlayplay_real, …);
                    // anything else is PrizePicks' assumed flat slip
                    de.best.source.endsWith("_real")
                      ? [fmtAmerican(de.best.american), de.best.multiplier ? `${de.best.multiplier}x` : null]
                          .filter(Boolean).join(" ") || "real price"
                      : "PP assumed"
                  } · ${de.best.platform}`
                : "no priced side"
            }
          >
            {de ? fmtEdgePts(de.best.edge) : "—"}
            {de && !de.calibrated && (
              <span className="ml-0.5 align-super text-[8px] font-normal uppercase text-faint">r</span>
            )}
          </span>
        </>
      ) : (
        <span className="text-[10px] text-faint">{skipReasonLabel(prop.skip_reason)}</span>
      )}
    </button>
  );
}
