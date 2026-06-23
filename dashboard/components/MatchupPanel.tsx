import type { ReactNode } from "react";
import type { Prop } from "@/lib/types";
import { fmtPct } from "@/lib/format";

function Row({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex items-center justify-between py-1 text-xs">
      <span className="text-faint">{label}</span>
      <span className="font-mono text-zinc-300">{value ?? "—"}</span>
    </div>
  );
}

export function MatchupPanel({ prop }: { prop: Prop | null }) {
  const oc = (prop?.opponent_context ?? null) as Record<string, unknown> | null;
  const cond = (prop?.conditions ?? null) as Record<string, unknown> | null;
  const weather = (cond?.weather ?? null) as Record<string, unknown> | null;
  const isPitcher = !!oc && "opp_team" in oc;

  return (
    <div className="space-y-4">
      <section className="rounded-lg border border-line bg-panel p-4">
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-muted">Matchup &amp; opponent</h3>
        {!oc ? (
          <div className="text-xs text-faint">
            {prop ? `vs ${prop.opponent ?? "—"} — opponent data not in this scan yet.` : "—"}
          </div>
        ) : isPitcher ? (
          <>
            <div className="mb-2 text-sm text-zinc-300">vs {String(oc.opp_team ?? "—")} lineup</div>
            <Row label="Opp K%" value={oc.opp_k_pct != null ? fmtPct(oc.opp_k_pct as number, 1) : "—"} />
            <Row label="Opp OBP" value={oc.opp_obp != null ? String(oc.opp_obp) : "—"} />
            <Row label="K matchup" value={oc.k_factor != null ? `×${oc.k_factor}` : "—"} />
          </>
        ) : (
          <>
            <div className="mb-2 text-sm text-zinc-300">vs {String(oc.opp_starter ?? "—")}</div>
            <Row label="Starter BAA" value={oc.opp_starter_baa != null ? String(oc.opp_starter_baa) : "—"} />
            <Row label="Hit matchup" value={oc.pitcher_factor != null ? `×${oc.pitcher_factor}` : "—"} />
          </>
        )}
      </section>

      <section className="rounded-lg border border-line bg-panel p-4">
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wider text-muted">Conditions</h3>
        <div className="mb-1 text-sm text-zinc-300">{String(cond?.venue ?? prop?.venue ?? "—")}</div>
        <Row label="Park factor" value={cond?.park_factor != null ? String(cond.park_factor) : "—"} />
        {weather ? (
          <>
            <Row label="Weather" value={String(weather.condition ?? "—")} />
            <Row label="Temp" value={weather.temp_f != null ? `${String(weather.temp_f)}°` : "—"} />
            <Row label="Wind" value={String(weather.wind ?? "—")} />
          </>
        ) : (
          <div className="mt-1 text-[10px] text-faint">Weather posts closer to first pitch.</div>
        )}
      </section>
    </div>
  );
}
