"use client";
import type { Feed } from "@/lib/nav";

const ITEMS: { feed: Feed; label: string; accent: string; short: string }[] = [
  { feed: "reasoning", label: "Reasoning", accent: "border-emerald-400 text-emerald-400", short: "RSN" },
  { feed: "market", label: "Market EV", accent: "border-sky-400 text-sky-400", short: "MKT" },
  { feed: "discrepancy", label: "Line Disc.", accent: "border-violet-400 text-violet-400", short: "DISC" },
  { feed: "live", label: "Live", accent: "border-amber-400 text-amber-400", short: "LIVE" },
];
const SHARED: { feed: Feed; label: string; short: string }[] = [
  { feed: "ledger", label: "Ledger", short: "LGR" },
  { feed: "eval", label: "Eval", short: "EVAL" },
];

export function Sidebar({ feed, onChange }: { feed: Feed; onChange: (f: Feed) => void }) {
  const item = (f: Feed, label: string, accent?: string) => (
    <button key={f} onClick={() => onChange(f)}
      className={`w-full border-l-2 px-3 py-2 text-left text-sm ${
        feed === f
          ? `${accent ?? "border-zinc-100 text-zinc-100"} bg-panel font-medium`
          : "border-transparent text-faint hover:text-zinc-300"
      }`}>
      {label}
    </button>
  );
  return (
    <>
      {/* desktop: left rail */}
      <nav className="hidden w-40 shrink-0 border-r border-line pt-4 lg:block">
        <div className="mb-1 px-3 text-[10px] uppercase tracking-wider text-faint">Feeds</div>
        {ITEMS.map((i) => item(i.feed, i.label, i.accent))}
        <div className="my-3 border-t border-line" />
        {SHARED.map((i) => item(i.feed, i.label))}
      </nav>
      {/* mobile: bottom icon bar */}
      <nav className="fixed inset-x-0 bottom-0 z-10 flex justify-around border-t border-line bg-panel py-2 lg:hidden">
        {[...ITEMS, ...SHARED.map((s) => ({ ...s, accent: "" }))].map((i) => (
          <button key={i.feed} onClick={() => onChange(i.feed)}
            className={`px-2 text-[11px] ${feed === i.feed ? "font-medium text-zinc-100" : "text-faint"}`}>
            {i.short}
          </button>
        ))}
      </nav>
    </>
  );
}
