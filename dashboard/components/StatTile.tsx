import type { ReactNode } from "react";

export function StatTile({ label, value, sub, accent }:
  { label: string; value: ReactNode; sub?: string; accent?: string }) {
  return (
    <div className="rounded-md border border-line bg-bg px-3 py-2">
      <div className="text-[10px] uppercase tracking-wider text-faint">{label}</div>
      <div className={`font-mono text-lg ${accent ?? "text-zinc-100"}`}>{value}</div>
      {sub && <div className="text-[10px] text-faint">{sub}</div>}
    </div>
  );
}
