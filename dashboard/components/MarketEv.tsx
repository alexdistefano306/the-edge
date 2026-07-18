"use client";
import { useEffect, useMemo, useState } from "react";
import type { EvBoard, EvRow } from "@/lib/evBoard";
import {
  evSlipProb, isHighlighted, isNearMissRow, leaguesPresent, rankEdged, rowKey, rowLeague, samePlatform, tierLabel,
} from "@/lib/evBoard";
import { multiplierFor, potentialPayout } from "@/lib/ledger";
import type { Platform } from "@/lib/betTypes";
import { fmtPct } from "@/lib/format";

// per-league detail for a mixed-health source, e.g. "mlb ✓ 312 · wnba ✗ timeout" — tooltip only, no new visual weight
function sourceLeagueTitle(s: EvBoard["sources"][string]): string | undefined {
  if (!s.leagues) return undefined;
  return Object.entries(s.leagues)
    .map(([lg, ls]) => `${lg} ${ls.ok ? "✓" : "✗"} ${ls.ok ? (ls.props ?? "") : (ls.error ?? "")}`.trim())
    .join(" · ");
}

export function MarketEv() {
  const [board, setBoard] = useState<EvBoard | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [selected, setSelected] = useState<EvRow[]>([]);
  const [stake, setStake] = useState(10);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [leagueFilter, setLeagueFilter] = useState<string | null>(null); // null = All

  useEffect(() => {
    fetch("/api/ev", { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setBoard(j.board ?? null); setLoaded(true); })
      .catch(() => setLoaded(true));
  }, []);

  const leagues = useMemo(() => leaguesPresent(board?.props ?? []), [board]);
  const inFilter = (r: EvRow) => !leagueFilter || rowLeague(r) === leagueFilter;
  // Ranked best bet → worst (trust-adjusted edge), not just filtered.
  const edged = useMemo(() => rankEdged((board?.props ?? []).filter(inFilter)), [board, leagueFilter]);
  const near = useMemo(() => (board?.props ?? []).filter((r) => isNearMissRow(r) && inFilter(r)), [board, leagueFilter]);
  const platform = (selected[0]?.dfs_platform ?? "Underdog") as Platform;
  const mixOk = samePlatform(selected);
  const canSlip = selected.length >= 2 && selected.length <= 6 && mixOk;
  const winP = evSlipProb(selected);
  let multiplier = 0;
  try { multiplier = canSlip ? multiplierFor(platform, "Power", selected.length, selected.map(() => 1)) : 0; } catch { multiplier = 0; }
  const ev = canSlip && multiplier > 0 ? winP * stake * multiplier - stake : null;

  const toggle = (r: EvRow) =>
    setSelected((s) => s.some((x) => rowKey(x) === rowKey(r)) ? s.filter((x) => rowKey(x) !== rowKey(r)) : [...s, r]);

  async function logSlip() {
    setSaving(true); setMsg(null);
    try {
      const res = await fetch("/api/bets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platform, play_type: "Power", stake, feed: "market-ev",
          legs: selected.map((r) => ({ player: r.player, prop_type: r.prop_type, line: r.line,
            side: r.side, american: null, multiplier: 1, edge: r.market_edge })),
        }),
      });
      if (!res.ok) throw new Error(`save failed (${res.status})`);
      setSelected([]); setMsg("Logged to Ledger (market-ev).");
    } catch (e) { setMsg(String(e)); } finally { setSaving(false); }
  }

  if (!loaded) return <div className="mt-4 p-6 text-sm text-neutral-500">Loading market EV…</div>;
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
              title="pure market math: sportsbook consensus vs DFS breakevens — no model, no skill. Ranked best bet → worst by trust-adjusted edge.">
          Market EV · ranked · as of {when}
        </span>
        <span className="flex gap-2 text-xs">
          {Object.entries(board.sources).map(([name, s]) => (
            <span key={name} className={s.ok ? "text-emerald-400" : "text-red-400"} title={sourceLeagueTitle(s)}>
              {name} {s.ok ? "✓" : "✗"}
            </span>
          ))}
          <span className="text-neutral-600">unmatched {board.unmatched_count}</span>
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

      {edged.length === 0 && <div className="mb-3 text-neutral-600">No exact-line matches right now{Object.values(board.sources).every((s) => !s.ok) ? " — all book sources are dark (stale list)" : ""}.</div>}
      {edged.length > 0 && (
        <div className="mb-1 flex items-center gap-2 px-1 text-[10px] uppercase tracking-wide text-neutral-600">
          <span className="w-6">#</span>
          <span className="w-20">Platform</span>
          <span className="flex-1">Pick</span>
          <span className="w-24 text-right">P vs BE</span>
          <span className="w-12 text-right">Edge</span>
        </div>
      )}
      <div className="max-h-[28rem] overflow-y-auto">
        {edged.map((r, i) => {
          const on = selected.some((x) => rowKey(x) === rowKey(r));
          const hot = isHighlighted(r);
          const tier = tierLabel(r);
          return (
            <button key={rowKey(r)} onClick={() => toggle(r)}
              className={`flex w-full items-center gap-2 border-b border-neutral-900 py-1.5 text-left hover:bg-neutral-900 ${on ? "bg-neutral-900" : ""}`}>
              <span className="w-6 shrink-0 text-right font-mono text-xs text-neutral-500">{i + 1}</span>
              <span className="w-20 shrink-0">
                <span className="rounded bg-neutral-800 px-1.5 py-0.5 text-[11px] font-medium text-neutral-200" title="the app this bet lives on">
                  {r.dfs_platform}
                </span>
              </span>
              <span className="min-w-0 flex-1">
                <input type="checkbox" readOnly checked={on} className="mr-2 align-middle" />
                <span className="text-neutral-100">{r.player}</span>{" "}
                <span className="text-neutral-400">{r.prop_type} {r.side === "under" ? "u" : "o"}{r.line}</span>
                {r.line_gap && <span className="ml-2 text-[10px] text-neutral-600">via {r.book_line}{r.discrepancy ? ` (Δ${r.gap})` : ""}</span>}
                <span className="ml-2 text-[10px] text-neutral-600" title={r.one_sided ? "one-sided price, vig estimated" : undefined}>
                  {r.books.join("+")}{r.one_sided ? "~" : ""}
                </span>
                {r.line_gap && <span className="ml-1 text-[10px] text-amber-500/80" title={r.discrepancy ? `${r.translation} · discrepancy Δ${r.gap} (${r.gap_sigma}σ), shrunk toward breakeven` : r.translation}>{r.discrepancy ? "gap!" : "gap"}</span>}
                {tier && <span className="ml-1 text-[10px] text-neutral-600" title="DFS-app-anchored consensus, not a two-sided sportsbook read">{tier}</span>}
                {leagues.length > 1 && <span className="ml-1 text-[10px] text-neutral-600">{rowLeague(r).toUpperCase()}</span>}
              </span>
              <span className="w-24 shrink-0 text-right text-neutral-500">{fmtPct(r.consensus_p)} vs {fmtPct(r.dfs_breakeven)}</span>
              <span className={`w-12 shrink-0 text-right font-mono font-medium ${hot ? "text-emerald-400" : "text-neutral-300"}`}>
                {r.market_edge != null ? `${r.market_edge >= 0 ? "+" : ""}${(r.market_edge * 100).toFixed(1)}` : "—"}
              </span>
            </button>
          );
        })}
      </div>

      {near.length > 0 && (
        <details className="mt-2 text-xs text-neutral-600">
          <summary>{near.length} near-matches (books price a different line — different bet, no edge claimed)</summary>
          {near.map((r) => (
            <div key={rowKey(r) + String(r.book_line)} className="py-0.5">
              {r.player} {r.prop_type} — DFS {r.line} vs books {r.book_line}
              {leagues.length > 1 && <span className="ml-2 text-[10px] text-neutral-600">{rowLeague(r).toUpperCase()}</span>}
            </div>
          ))}
        </details>
      )}

      <div className="mt-4 border-t border-neutral-800 pt-3">
        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Slip ({selected.length} legs · {platform})</div>
        {!mixOk && <div className="mb-2 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">Legs span platforms — a slip lives on one app; deselect until one platform remains.</div>}
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-xs text-neutral-500">stake $
            <input type="number" value={stake} min={1} onChange={(e) => setStake(Number(e.target.value))}
              className="ml-1 w-20 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" />
          </label>
          <span className="text-xs text-neutral-500">win {selected.length ? fmtPct(winP) : "—"} · EV {ev != null ? `$${ev.toFixed(2)}` : "—"}{multiplier > 0 ? ` @ ${multiplier}x` : ""}</span>
          <button disabled={!canSlip || saving || stake <= 0} onClick={logSlip}
            className="rounded bg-blue-700 px-3 py-1.5 font-medium text-white disabled:opacity-40">
            {saving ? "Saving…" : "Log slip (market-ev)"}
          </button>
        </div>
        {msg && <div className="mt-2 text-xs text-neutral-400">{msg}</div>}
      </div>
    </div>
  );
}
