"use client";
import { useEffect, useState } from "react";
import type { Health, RobotStatus } from "@/lib/health";
import type { Slip } from "@/lib/betTypes";
import { etDateString } from "@/lib/dates";
import { fmtSignedMoney } from "@/lib/format";

const DOT: Record<RobotStatus, string> = {
  ok: "bg-emerald-400", late: "bg-amber-400", stale: "bg-red-400", unknown: "bg-zinc-600",
};

export function StatusBar() {
  const [health, setHealth] = useState<Health | null>(null);
  const [todayPl, setTodayPl] = useState<number | null>(null);
  const [todayStaked, setTodayStaked] = useState<number | null>(null);
  const [bankroll, setBankroll] = useState<number | null>(null);

  useEffect(() => {
    const load = () => {
      fetch("/api/health", { cache: "no-store" }).then((r) => r.json())
        .then((j) => setHealth(j.health ?? null)).catch(() => {});
      fetch("/api/bets", { cache: "no-store" }).then((r) => r.json())
        .then((j) => {
          const today = etDateString();
          const slips: Slip[] = j.slips ?? [];
          setTodayPl(slips.filter((s) => s.date === today && s.result !== "Pending")
            .reduce((a, s) => a + s.actual_pl, 0));
          setTodayStaked(slips.filter((s) => s.date === today).reduce((a, s) => a + s.stake, 0));
        }).catch(() => {});
    };
    load();
    const v = Number(localStorage.getItem("edge.bankroll"));
    if (Number.isFinite(v) && v > 0) setBankroll(v);
    const t = setInterval(load, 5 * 60_000);
    return () => clearInterval(t);
  }, []);

  const scanned = health?.boardAt
    ? new Date(health.boardAt).toLocaleString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET"
    : "—";
  const dots: [string, RobotStatus][] = health
    ? [["scan", health.scan], ["ev", health.ev], ["grade", health.grade], ["clv", health.clv], ["settle", health.settle]]
    : [];

  return (
    <div className="flex items-center justify-between border-b border-line bg-panel px-4 py-1.5 text-xs">
      <div className="flex items-center gap-3">
        <span className="font-medium text-zinc-100">The Edge</span>
        <span className="text-faint">scanned {scanned}</span>
      </div>
      <div className="flex items-center gap-3">
        {dots.map(([name, s]) => (
          <span key={name} className="flex items-center gap-1 text-faint" title={`${name}: ${s}`}>
            <span className={`inline-block h-1.5 w-1.5 rounded-full ${DOT[s]}`} />{name}
          </span>
        ))}
      </div>
      <div className="flex items-center gap-3 font-mono">
        {bankroll != null && <span className="text-muted">bank ${bankroll.toFixed(0)}</span>}
        {todayPl != null && <span className={todayPl > 0 ? "text-emerald-400" : todayPl < 0 ? "text-red-400" : "text-faint"}>today {fmtSignedMoney(todayPl)}</span>}
        {bankroll != null && todayStaked != null && (
          <span className={todayStaked > bankroll * 0.05 ? "text-amber-400" : "text-muted"}
                title="pre-registered cap: nightly total ≤ 5% of bankroll (see runbook decision rules)">
            risk ${todayStaked.toFixed(0)}/${(bankroll * 0.05).toFixed(0)}
          </span>
        )}
      </div>
    </div>
  );
}
