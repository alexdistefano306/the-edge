"use client";
import { useMemo, useState } from "react";
import type { Board } from "@/lib/types";
import { EMPTY_FILTERS, filterProps, sortProps, type FilterState, type SortKey } from "@/lib/filters";
import { Header } from "./Header";
import { SummaryBar } from "./SummaryBar";
import { ViewToggle, type View } from "./ViewToggle";
import { Filters } from "./Filters";
import { PropTable } from "./PropTable";
import { DrillDown } from "./DrillDown";

export function DashboardShell({ board }: { board: Board }) {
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

  return (
    <main className="mx-auto max-w-6xl px-5 py-8">
      <Header board={board} exportProps={focusProps} />
      <div className="mb-5"><SummaryBar counts={board.source_counts} /></div>
      <ViewToggle view={view} onChange={setView} boardCount={board.props.length} />
      {view === "board" && <Filters all={board.props} value={filters} onChange={setFilters} />}
      <div className="mt-4 grid grid-cols-1 gap-5 lg:grid-cols-[1fr_minmax(380px,440px)]">
        <PropTable props={rows} selectedId={selected?.id ?? null} onSelect={setSelectedId} />
        <DrillDown prop={selected} />
      </div>
    </main>
  );
}
