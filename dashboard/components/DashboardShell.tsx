"use client";
import { useEffect, useMemo, useState } from "react";
import type { Board } from "@/lib/types";
import type { Slip } from "@/lib/betTypes";
import { EMPTY_FILTERS, filterProps, sortProps, type FilterState, type SortKey } from "@/lib/filters";
import { Header } from "./Header";
import { MetricStrip } from "./MetricStrip";
import { ViewToggle, type View } from "./ViewToggle";
import { Filters } from "./Filters";
import { PropTable } from "./PropTable";
import { FeaturedProp } from "./FeaturedProp";
import { MatchupPanel } from "./MatchupPanel";
import { BetForm } from "./BetForm";
import { Ledger } from "./Ledger";
import { Builder } from "./Builder";
import { ClvPanel } from "./ClvPanel";
import { EvalPanel } from "./EvalPanel";
import { MarketEv } from "./MarketEv";

export function DashboardShell({ board, live }: { board: Board; live: boolean }) {
  const [view, setView] = useState<View>("focus");
  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const focusProps = useMemo(() => board.props.filter((p) => p.in_focus), [board]);
  const sortKey: SortKey = view === "focus" ? "rank" : "prob_over";

  const rows = useMemo(() => {
    const base = view === "focus" ? focusProps : filterProps(board.props, filters);
    return sortProps(base, sortKey);
  }, [view, focusProps, board, filters, sortKey]);

  const selected = useMemo(
    () => board.props.find((p) => p.id === selectedId) ?? rows[0] ?? null,
    [board, selectedId, rows]
  );

  const [slips, setSlips] = useState<Slip[]>([]);
  const refreshSlips = async () => {
    try {
      const res = await fetch("/api/bets", { cache: "no-store" });
      if (res.ok) setSlips((await res.json()).slips ?? []);
    } catch { /* leave slips as-is; ledger shows empty */ }
  };
  useEffect(() => { if (view === "ledger") void refreshSlips(); }, [view]);

  return (
    <main className="mx-auto max-w-7xl px-4 py-6">
      <Header board={board} exportProps={focusProps} live={live} />
      <div className="mb-4"><MetricStrip board={board} /></div>
      <ViewToggle view={view} onChange={setView} boardCount={board.props.length} />
      {view === "board" && <Filters all={board.props} value={filters} onChange={setFilters} />}
      {view === "builder" ? (
        <Builder boardProps={board.props} onSaved={() => { setView("ledger"); void refreshSlips(); }} />
      ) : view === "market" ? (
        <MarketEv />
      ) : view === "clv" ? (
        <ClvPanel />
      ) : view === "eval" ? (
        <EvalPanel />
      ) : view === "ledger" ? (
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
          <BetForm boardProps={board.props} onSaved={refreshSlips} />
          <Ledger slips={slips} onChanged={refreshSlips} />
        </div>
      ) : (
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)_300px]">
          <div className="lg:max-h-[74vh] lg:overflow-y-auto">
            <PropTable props={rows} selectedId={selected?.id ?? null} onSelect={setSelectedId} />
          </div>
          <FeaturedProp prop={selected} />
          <MatchupPanel prop={selected} />
        </div>
      )}
    </main>
  );
}
