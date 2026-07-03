"use client";
import { useEffect, useState } from "react";
import type { SkillPick } from "@/lib/airtableServer";
import type { ClvSummary } from "@/lib/clv";
import { fmtPct } from "@/lib/format";

const fmtClv = (v: number | null) =>
  v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(1)}`;
const clvColor = (v: number | null) =>
  v == null ? "text-neutral-600" : v > 0 ? "text-emerald-400" : v < 0 ? "text-red-400" : "text-neutral-400";

export function ClvPanel() {
  const [picks, setPicks] = useState<SkillPick[]>([]);
  const [summary, setSummary] = useState<ClvSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [days, setDays] = useState(14);

  useEffect(() => {
    fetch(`/api/clv?days=${days}`, { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setPicks(j.picks ?? []); setSummary(j.summary ?? null); setError(j.error ?? null); })
      .catch((e) => setError(String(e)));
  }, [days]);

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-xs uppercase tracking-wide text-neutral-500" title="closing-line value: positive = the market moved toward your pick after you made it">
          CLV — picks vs closing lines
        </span>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs">
          <option value={7}>7 days</option><option value={14}>14 days</option><option value={30}>30 days</option><option value={60}>60 days</option>
        </select>
      </div>
      {error && <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">CLV failed to load: {error}</div>}

      {summary && summary.scored > 0 ? (
        <>
          <div className="mb-3 grid grid-cols-3 gap-3">
            <Tile label="Avg CLV" value={fmtClv(summary.avgClv)} accent={summary.avgClv > 0 ? "pos" : summary.avgClv < 0 ? "neg" : undefined} />
            <Tile label="Beat rate" value={`${fmtPct(summary.beat / summary.scored)} · ${fmtPct(summary.matched / summary.scored)} · ${fmtPct(summary.behind / summary.scored)}`} sub="beat · matched · behind" />
            <Tile label="Picks scored" value={String(summary.scored)} />
          </div>
          {summary.bet && summary.noBet && (
            <div className="mb-3 rounded border border-neutral-800 bg-neutral-900/50 p-2 text-xs">
              <span className="text-neutral-500">Selectivity: </span>
              BET picks avg CLV <span className={clvColor(summary.bet.avgClv)}>{fmtClv(summary.bet.avgClv)}</span> ({summary.bet.scored})
              {" · "}NO-BET picks <span className={clvColor(summary.noBet.avgClv)}>{fmtClv(summary.noBet.avgClv)}</span> ({summary.noBet.scored})
              <span className="ml-1 text-neutral-600" title="if BET picks beat the close and NO-BETs don't, the skill's selectivity is doing real work">ⓘ</span>
            </div>
          )}
          {Object.keys(summary.byPropType).length > 0 && (
            <div className="mb-3 text-xs text-neutral-500">
              {Object.entries(summary.byPropType).map(([prop, g]) =>
                `${prop}: ${fmtClv(g.avgClv)} (${g.scored})`).join(" · ")}
            </div>
          )}
        </>
      ) : !error && (
        <div className="mb-3 text-neutral-600">No scored picks yet — CLV appears the morning after your first logged picks.</div>
      )}

      <div className="max-h-96 overflow-y-auto">
        {picks.map((p, i) => (
          <div key={i} className="flex items-center justify-between border-b border-neutral-900 py-1">
            <span>
              <span className="mr-2 text-neutral-600">{p.game_date.slice(5)}</span>
              {p.player} {p.prop_type} {p.direction === "under" ? "u" : "o"}{p.line}
              {p.bet_status && <span className={`ml-2 text-[10px] uppercase tracking-wide ${p.bet_status.toUpperCase().includes("NO") ? "text-neutral-600" : "text-emerald-300"}`}>{p.bet_status}</span>}
            </span>
            <span>
              <span className="mr-3 text-neutral-500">{p.line} → {p.closing_line ?? "—"}</span>
              <span className={clvColor(p.clv)}>{fmtClv(p.clv)}</span>
            </span>
          </div>
        ))}
        {picks.length === 0 && !error && <div className="py-4 text-neutral-600">No picks in this window.</div>}
      </div>
    </div>
  );
}

function Tile({ label, value, sub, accent }: { label: string; value: string; sub?: string; accent?: "pos" | "neg" }) {
  const color = accent === "pos" ? "text-emerald-400" : accent === "neg" ? "text-red-400" : "text-neutral-200";
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`text-lg font-medium ${color}`}>{value}</div>
      {sub && <div className="text-[10px] text-neutral-600">{sub}</div>}
    </div>
  );
}
