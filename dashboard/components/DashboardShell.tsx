"use client";
import { useEffect, useMemo, useState } from "react";
import type { Board } from "@/lib/types";
import type { Slip } from "@/lib/betTypes";
import { EMPTY_FILTERS, filterProps, sortProps, type FilterState, type SortKey } from "@/lib/filters";
import { DEFAULT_NAV, parseHash, toHash, type NavState } from "@/lib/nav";
import { Header } from "./Header";
import { MetricStrip } from "./MetricStrip";
import { StatusBar } from "./StatusBar";
import { Sidebar } from "./Sidebar";
import { ReasoningTabs } from "./ReasoningTabs";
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
import { LineDiscrepancy } from "./LineDiscrepancy";
import { LiveBoard } from "./LiveBoard";

export function DashboardShell({ board, live, scorecard = null }:
  { board: Board; live: boolean; scorecard?: Record<string, unknown> | null }) {
  const [nav, setNav] = useState<NavState>(DEFAULT_NAV);
  useEffect(() => {
    setNav(parseHash(window.location.hash));
    const onHash = () => setNav(parseHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const go = (next: NavState) => { window.location.hash = toHash(next); setNav(next); };

  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const focusProps = useMemo(() => board.props.filter((p) => p.in_focus), [board]);
  const sortKey: SortKey = nav.sub === "focus" ? "rank" : "prob_over";
  const rows = useMemo(() => {
    const base = nav.sub === "focus" ? focusProps : filterProps(board.props, filters);
    return sortProps(base, sortKey);
  }, [nav.sub, focusProps, board, filters, sortKey]);
  const selected = useMemo(
    () => board.props.find((p) => p.id === selectedId) ?? rows[0] ?? null,
    [board, selectedId, rows]
  );

  const [slips, setSlips] = useState<Slip[]>([]);
  const refreshSlips = async () => {
    try {
      const res = await fetch("/api/bets", { cache: "no-store" });
      if (res.ok) setSlips((await res.json()).slips ?? []);
    } catch { /* ledger shows empty */ }
  };
  useEffect(() => { if (nav.feed === "ledger") void refreshSlips(); }, [nav.feed]);

  return (
    <>
      <StatusBar />
      <div className="mx-auto flex max-w-7xl">
        <Sidebar feed={nav.feed} onChange={(feed) => go({ feed, sub: nav.sub })} />
        <main className="min-w-0 flex-1 px-4 py-4 pb-16 lg:pb-6">
          {nav.feed === "reasoning" && (
            <>
              <Header board={board} exportProps={focusProps} live={live} scorecard={scorecard} />
              <div className="mb-4"><MetricStrip board={board} /></div>
              <ReasoningTabs sub={nav.sub} onChange={(sub) => go({ feed: "reasoning", sub })} boardCount={board.props.length} />
              {nav.sub === "board" && <Filters all={board.props} value={filters} onChange={setFilters} />}
              {nav.sub === "builder" ? (
                <Builder boardProps={board.props} onSaved={() => { go({ feed: "ledger", sub: "focus" }); void refreshSlips(); }} />
              ) : (
                <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)_300px]">
                  <div className="lg:max-h-[74vh] lg:overflow-y-auto">
                    <PropTable props={rows} selectedId={selected?.id ?? null} onSelect={setSelectedId} />
                  </div>
                  <FeaturedProp prop={selected} />
                  <MatchupPanel prop={selected} />
                </div>
              )}
            </>
          )}
          {nav.feed === "market" && <MarketEv />}
          {nav.feed === "discrepancy" && <LineDiscrepancy />}
          {nav.feed === "live" && <LiveBoard />}
          {nav.feed === "ledger" && (
            <div className="mt-2 grid grid-cols-1 gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
              <BetForm boardProps={board.props} onSaved={refreshSlips} />
              <Ledger slips={slips} onChanged={refreshSlips} />
            </div>
          )}
          {nav.feed === "eval" && (
            <>
              <EvalPanel />
              <div className="mt-6 border-t border-line pt-2">
                <div className="mt-2 text-[10px] uppercase tracking-wider text-faint">Closing-line value</div>
                <ClvPanel />
              </div>
            </>
          )}
        </main>
      </div>
    </>
  );
}
