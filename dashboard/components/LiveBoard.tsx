"use client";
import { useEffect, useRef, useState } from "react";
import type { LiveBoardData, LiveAlert } from "@/lib/liveBoard";
import { fmtPct } from "@/lib/format";
import { LiveOffline } from "./LiveOffline";

const akey = (a: LiveAlert) => `${a.player}|${a.prop_type}|${a.line}|${a.side}`;

export function LiveBoard() {
  const [board, setBoard] = useState<LiveBoardData | null>(null);
  const [notify, setNotify] = useState(false);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    let stop = false;
    const poll = async () => {
      try {
        const j = await (await fetch("/api/live", { cache: "no-store" })).json();
        if (!stop) setBoard(j.board ?? null);
      } catch { if (!stop) setBoard(null); }
    };
    void poll();
    const t = setInterval(poll, 5_000);
    return () => { stop = true; clearInterval(t); };
  }, []);

  useEffect(() => {
    if (!board || !notify || typeof Notification === "undefined") return;
    for (const a of board.alerts) {
      const k = akey(a);
      if (!seen.current.has(k)) {
        seen.current.add(k);
        if (Notification.permission === "granted") {
          new Notification(`Live EV: ${a.player} ${a.prop_type} ${a.side} ${a.line}`,
            { body: `+${((a.market_edge ?? 0) * 100).toFixed(1)} pts · ${a.context ?? ""}` });
        }
      }
    }
  }, [board, notify]);

  if (!board) return <LiveOffline />;

  const ageS = Math.round((Date.now() - new Date(board.generated_at).getTime()) / 1000);
  return (
    <div className="mt-4 space-y-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs uppercase tracking-wider text-amber-400">Live · tick {board.tick_seconds}s · {ageS}s ago</span>
        <span className="flex items-center gap-3 text-xs">
          {Object.entries(board.sources).map(([n, s]) => (
            <span key={n} className={s.ok ? "text-emerald-400" : "text-red-400"}>{n} {s.ok ? "✓" : "✗"}</span>
          ))}
          <label className="flex items-center gap-1 text-faint">
            <input type="checkbox" checked={notify}
              onChange={(e) => { setNotify(e.target.checked); if (e.target.checked && typeof Notification !== "undefined") void Notification.requestPermission(); }} />
            notify
          </label>
        </span>
      </div>

      <div className="rounded-lg border border-line bg-panel p-3">
        <div className="mb-2 text-[10px] uppercase tracking-wider text-faint">Alerts ({board.alerts.length})</div>
        {board.alerts.length === 0 && <div className="py-3 text-faint">No live edges ≥ +4.0 pts right now.</div>}
        {board.alerts.map((a) => (
          <div key={akey(a)} className="flex items-center justify-between border-b border-line/50 py-1.5 last:border-0">
            <span>
              <span className="font-medium text-zinc-100">{a.player}</span> {a.prop_type} {a.side} {a.line}
              {a.context && <span className="ml-2 text-faint">{a.context}</span>}
            </span>
            <span className="font-mono">
              <span className="mr-3 text-muted">{fmtPct(a.consensus_p)} vs {fmtPct(a.dfs_breakeven)}</span>
              <span className="font-medium text-amber-400">+{((a.market_edge ?? 0) * 100).toFixed(1)}</span>
              <span className="ml-2 text-[10px] text-faint">{a.books.join("+")}</span>
            </span>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {board.games.map((g) => (
          <div key={String(g.game_pk)} className="rounded-lg border border-line bg-panel p-3 text-xs">
            <div className="text-faint">{g.half} {g.inning} · {g.outs} out</div>
            <div className="mt-1 text-zinc-200">{g.pitcher ?? "—"} <span className="text-faint">P{g.pitcher_pitch_count ?? "—"}</span></div>
            <div className="text-muted">vs {g.batter ?? "—"}</div>
          </div>
        ))}
      </div>

      {board.closed_recent.length > 0 && (
        <details className="text-xs text-faint">
          <summary>recently expired ({board.closed_recent.length})</summary>
          {board.closed_recent.map((a, i) => (
            <div key={i} className="py-0.5">{a.player} {a.prop_type} {a.side} {a.line} — edge closed</div>
          ))}
        </details>
      )}
      <div className="text-[10px] text-faint">
        Night: {board.summary.alerts_opened + board.summary.alerts_closed} alerts · {board.summary.snapshots} snapshots archived ·
        execution is manual — log taken bets in the Ledger with feed <span className="text-amber-400">live-ev</span>.
      </div>
    </div>
  );
}
