import type { Prop } from "@/lib/types";

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between py-1 text-xs">
      <span className="text-faint">{label}</span>
      <span className="font-mono text-zinc-500">{value}</span>
    </div>
  );
}

function PhaseTag() {
  return <span className="rounded bg-line px-1.5 py-0.5 text-[9px] uppercase tracking-wider text-faint">Phase D</span>;
}

export function MatchupPanel({ prop }: { prop: Prop | null }) {
  return (
    <div className="space-y-4">
      <section className="rounded-lg border border-line bg-panel p-4">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-xs font-medium uppercase tracking-wider text-muted">Matchup &amp; opponent</h3>
          <PhaseTag />
        </div>
        <div className="mb-2 text-sm text-zinc-300">{prop ? `vs ${prop.opponent ?? "—"}` : "—"}</div>
        <Row label="Opp. starter" value="—" />
        <Row label="ERA / xERA" value="—" />
        <Row label="K%" value="—" />
        <Row label="BB%" value="—" />
        <Row label="WHIP" value="—" />
        <Row label="Bullpen rank" value="—" />
        <div className="mt-2 text-[10px] text-faint">Opponent data wires in the next phase.</div>
      </section>

      <section className="rounded-lg border border-line bg-panel p-4">
        <div className="mb-2 flex items-center justify-between">
          <h3 className="text-xs font-medium uppercase tracking-wider text-muted">Weather</h3>
          <PhaseTag />
        </div>
        <div className="mb-1 text-sm text-zinc-300">{prop?.venue ?? "—"}</div>
        <Row label="Temp" value="—" />
        <Row label="Wind" value="—" />
        <Row label="Precip" value="—" />
      </section>
    </div>
  );
}
