"use client";
import type { ReasoningSub } from "@/lib/nav";

export function ReasoningTabs({ sub, onChange, boardCount }:
  { sub: ReasoningSub; onChange: (s: ReasoningSub) => void; boardCount: number }) {
  const tab = (s: ReasoningSub, label: string) => (
    <button key={s} onClick={() => onChange(s)}
      className={`pb-2 text-sm ${sub === s ? "border-b-2 border-zinc-100 font-medium text-zinc-100" : "text-faint"}`}>
      {label}
    </button>
  );
  return (
    <div className="flex gap-5 border-b border-line">
      {tab("focus", "Focus")}
      {tab("board", `Board · ${boardCount.toLocaleString()}`)}
      {tab("builder", "Builder")}
    </div>
  );
}
