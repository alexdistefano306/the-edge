"use client";
import { useState } from "react";
import type { Slip, SlipResult, FeedTag } from "@/lib/betTypes";
import { summarizeLedger } from "@/lib/ledger";
import { fmtMoney, fmtSignedMoney, fmtRoi } from "@/lib/format";

const SETTLE_OPTIONS: SlipResult[] = ["Win", "Partial", "Loss"];

export function Ledger({ slips, onChanged }: { slips: Slip[]; onChanged: () => void }) {
  const [feed, setFeed] = useState<"all" | FeedTag>("all");
  const visible = feed === "all" ? slips : slips.filter((s) => s.feed === feed);
  const s = summarizeLedger(visible);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function settle(slip: Slip, result: SlipResult) {
    if (!slip.id) return;
    const body: Record<string, unknown> = { result };
    if (result === "Partial") {
      const v = prompt(`Actual P/L for this partial (dollars, e.g. 5 or -8):`);
      if (v === null) return;
      body.actual_pl = Number(v);
    }
    setBusyId(slip.id);
    try {
      const res = await fetch(`/api/bets/${slip.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error((await res.json()).error ?? `HTTP ${res.status}`);
      onChanged();
    } catch (e) {
      alert(String(e));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="text-sm">
      <div className="mb-3 flex items-center justify-between">
        <span className="text-xs uppercase tracking-wide text-neutral-500">Ledger</span>
        <select value={feed} onChange={(e) => setFeed(e.target.value as "all" | FeedTag)}
          className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs">
          <option value="all">all feeds</option>
          <option value="reasoning">reasoning</option>
          <option value="market-ev">market-ev</option>
          <option value="live-ev">live-ev</option>
        </select>
      </div>
      <div className="mb-4 flex flex-wrap gap-6 rounded border border-neutral-800 bg-neutral-950 px-4 py-3">
        <Stat label="P/L" value={fmtSignedMoney(s.pl)} accent={s.pl >= 0 ? "pos" : "neg"} />
        <Stat label="ROI" value={fmtRoi(s.staked > 0 ? s.roi : null)} accent={s.roi >= 0 ? "pos" : "neg"} />
        <Stat label="Staked" value={fmtMoney(s.staked)} />
        <Stat label="Record" value={`${s.wins}–${s.losses}–${s.partials}`} />
        <Stat label="Pending" value={String(s.pending)} />
      </div>

      <table className="w-full border-collapse">
        <thead>
          <tr className="border-b border-neutral-800 text-left text-xs uppercase tracking-wide text-neutral-500">
            <th className="py-2">Date</th><th>Platform</th><th>Slip</th><th className="text-right">Stake</th>
            <th className="text-right">Mult</th><th className="text-right">P/L</th><th>Result</th><th></th>
          </tr>
        </thead>
        <tbody>
          {visible.length === 0 && <tr><td colSpan={8} className="py-6 text-center text-neutral-600">No slips yet.</td></tr>}
          {visible.map((slip) => (
            <tr key={slip.id} className="border-b border-neutral-900">
              <td className="py-2 text-neutral-400">{slip.date}</td>
              <td className="text-neutral-300">{slip.platform}
                <span className={`ml-2 text-[10px] uppercase tracking-wide ${slip.feed === "market-ev" ? "text-blue-400" : slip.feed === "live-ev" ? "text-amber-400" : "text-neutral-600"}`}>{slip.feed}</span>
              </td>
              <td className="text-neutral-300">{slip.play_type} {slip.size} · {slip.legs.map((l) => `${l.player.split(" ").slice(-1)} ${l.side === "over" ? "o" : "u"}${l.line}`).join(", ")}</td>
              <td className="text-right text-neutral-400">{fmtMoney(slip.stake)}</td>
              <td className="text-right text-neutral-400">{slip.multiplier.toFixed(2)}×</td>
              <td className={`text-right ${slip.actual_pl > 0 ? "text-emerald-400" : slip.actual_pl < 0 ? "text-red-400" : "text-neutral-500"}`}>
                {slip.result === "Pending" ? "—" : fmtSignedMoney(slip.actual_pl)}
              </td>
              <td className="text-neutral-300">{slip.result}{slip.settled_by ? <span className="ml-1 text-xs text-neutral-600">({slip.settled_by})</span> : null}</td>
              <td className="text-right">
                {busyId === slip.id ? <span className="text-neutral-600">…</span> : (
                  <span className="flex justify-end gap-1">
                    {SETTLE_OPTIONS.map((r) => (
                      <button key={r} onClick={() => settle(slip, r)} title={`Set ${r}`}
                        className="rounded border border-neutral-700 px-1.5 py-0.5 text-xs text-neutral-400 hover:bg-neutral-800">
                        {r[0]}
                      </button>
                    ))}
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: "pos" | "neg" }) {
  const color = accent === "pos" ? "text-emerald-400" : accent === "neg" ? "text-red-400" : "text-neutral-200";
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`text-lg font-medium ${color}`}>{value}</div>
    </div>
  );
}
