export type View = "focus" | "board" | "ledger" | "builder" | "clv" | "eval" | "market";

export function ViewToggle({ view, onChange, boardCount }:
  { view: View; onChange: (v: View) => void; boardCount: number }) {
  const tab = (v: View, label: string) => (
    <button
      onClick={() => onChange(v)}
      className={`pb-2 text-sm ${view === v ? "border-b-2 border-zinc-100 font-medium text-zinc-100" : "text-faint"}`}
    >
      {label}
    </button>
  );
  return (
    <div className="flex gap-5 border-b border-line">
      {tab("focus", "Focus")}
      {tab("board", `Board · ${boardCount.toLocaleString()}`)}
      {tab("ledger", "Ledger")}
      {tab("builder", "Builder")}
      {tab("market", "Market EV")}
      {tab("clv", "CLV")}
      {tab("eval", "Eval")}
    </div>
  );
}
