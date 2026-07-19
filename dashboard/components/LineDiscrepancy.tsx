"use client";
import { useEffect, useMemo, useState } from "react";
import type { EvBoard } from "@/lib/evBoard";
// The exported component is `LineDiscrepancy`; alias the row type to avoid the
// name clash while keeping the component name the nav wiring expects.
import type { LineDiscrepancy as DiscEntry } from "@/lib/discrepancy";
import {
  booksInBoard, discLeagues, clusterPoints, directionPill, fmtLine,
  isOutlierCell, pillToneClass,
} from "@/lib/discrepancy";
import { BookLogo } from "./BookLogo";

// Compact number-line proof of "N bunched, 1 off": a thin rule with a dot per
// distinct line value at its normalized x; outlier dots amber, the rest light.
// Dots at the same value overlap (correct -- that's the bunch). Min/max labels
// bracket the ends. ~120px wide so it never blows out the column.
function ClusterStrip({ entry }: { entry: DiscEntry }) {
  const points = clusterPoints(entry);
  if (points.length === 0) return <span className="text-neutral-700">—</span>;
  const min = points[0].value;
  const max = points[points.length - 1].value;
  return (
    <div className="w-[120px] px-1">
      <div className="mb-0.5 flex justify-between font-mono text-[9px] leading-none text-neutral-500">
        <span>{fmtLine(min)}</span>
        {max !== min && <span>{fmtLine(max)}</span>}
      </div>
      <div className="relative h-1.5">
        <div className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-neutral-700" />
        {points.map((p, i) => (
          <span
            key={i}
            className={`absolute top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-1 ring-neutral-950 ${
              p.role === "outlier" ? "bg-amber-400" : "bg-neutral-200"
            }`}
            style={{ left: `${p.x * 100}%` }}
            title={`${fmtLine(p.value)} · ${p.count} book${p.count === 1 ? "" : "s"}`}
          />
        ))}
      </div>
    </div>
  );
}

export function LineDiscrepancy() {
  const [board, setBoard] = useState<EvBoard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [leagueFilter, setLeagueFilter] = useState<string | null>(null); // null = All

  useEffect(() => {
    fetch("/api/ev", { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setBoard(j.board ?? null); setLoaded(true); })
      .catch(() => setLoaded(true));
  }, []);

  const entries = useMemo<DiscEntry[]>(() => board?.line_board ?? [], [board]);
  const leagues = useMemo(() => discLeagues(entries), [entries]);
  // line_board is already server-sorted best-first -- filter only, never re-sort.
  const filtered = useMemo(
    () => entries.filter((e) => !leagueFilter || e.league === leagueFilter),
    [entries, leagueFilter],
  );
  const books = useMemo(() => booksInBoard(filtered), [filtered]);

  if (!loaded) return <div className="mt-4 p-6 text-sm text-neutral-500">Loading line discrepancies…</div>;
  if (!board) return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-6 text-sm text-neutral-500">
      No EV board published yet — the ev robot hasn&apos;t run (or EV_BLOB_URL isn&apos;t set).
    </div>
  );

  const when = new Date(board.generated_at).toLocaleString("en-US",
    { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET";

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs uppercase tracking-wide text-neutral-500"
              title="cross-book line disagreement: where one book quotes a line off the consensus. Amber = the off-market book. Best-first order.">
          Line Discrepancy · {filtered.length} prop{filtered.length === 1 ? "" : "s"} · as of {when}
        </span>
      </div>

      {leagues.length > 1 && (
        <div className="mb-2 flex gap-3 text-xs">
          <button onClick={() => setLeagueFilter(null)}
            className={leagueFilter === null ? "text-neutral-200 underline underline-offset-4" : "text-neutral-500 hover:text-neutral-300"}>
            All
          </button>
          {leagues.map((lg) => (
            <button key={lg} onClick={() => setLeagueFilter(lg)}
              className={leagueFilter === lg ? "text-neutral-200 underline underline-offset-4" : "text-neutral-500 hover:text-neutral-300"}>
              {lg.toUpperCase()}
            </button>
          ))}
        </div>
      )}

      {filtered.length === 0 ? (
        <div className="text-neutral-600">No line discrepancies right now.</div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-xs">
            <thead>
              <tr className="border-b border-neutral-800 text-[10px] uppercase tracking-wide text-neutral-600">
                <th className="px-2 py-2 text-right font-normal">#</th>
                <th className="px-2 py-2 text-left font-normal">Prop</th>
                {books.map((b) => (
                  <th key={b} className="px-2 py-2 text-center font-normal">
                    <span className="flex justify-center"><BookLogo book={b} /></span>
                  </th>
                ))}
                <th className="px-2 py-2 text-center font-normal">Cons</th>
                <th className="px-2 py-2 text-center font-normal">Cluster</th>
                <th className="px-2 py-2 text-right font-normal">Δ</th>
                <th className="px-2 py-2 text-left font-normal">Play</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((entry, i) => {
                const pill = directionPill(entry);
                return (
                  <tr key={`${entry.league}|${entry.player}|${entry.prop_type}`}
                      className="border-b border-neutral-900 hover:bg-neutral-900/40">
                    <td className="px-2 py-2 text-right align-top font-mono text-neutral-500">{i + 1}</td>
                    <td className="px-2 py-2 align-top">
                      <div className="whitespace-nowrap text-neutral-100">{entry.player}</div>
                      <div className="text-[10px] text-neutral-500">
                        {entry.prop_type} · {entry.league.toUpperCase()}
                      </div>
                    </td>
                    {books.map((b) => {
                      const has = b in entry.lines;
                      const outlier = has && isOutlierCell(entry, b);
                      return (
                        <td key={b} className="px-2 py-2 text-center align-top">
                          {has ? (
                            <span className={`inline-block rounded px-1.5 py-0.5 font-mono ${
                              outlier ? "bg-amber-500/20 text-amber-300" : "text-neutral-200"
                            }`}>
                              {fmtLine(entry.lines[b])}
                            </span>
                          ) : (
                            <span className="text-neutral-700">—</span>
                          )}
                        </td>
                      );
                    })}
                    <td className="px-2 py-2 text-center align-top font-mono text-neutral-100">
                      {fmtLine(entry.consensus)}
                    </td>
                    <td className="px-2 py-2 align-top">
                      <ClusterStrip entry={entry} />
                    </td>
                    <td className="px-2 py-2 text-right align-top font-mono text-neutral-300">
                      {fmtLine(entry.top_delta)}
                    </td>
                    <td className="px-2 py-2 align-top">
                      {pill ? (
                        <span className={`inline-block whitespace-nowrap rounded border px-2 py-1 text-[10px] font-semibold leading-tight ${pillToneClass(pill.tone)}`}>
                          {pill.text}
                        </span>
                      ) : (
                        <span className="text-neutral-700">—</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
