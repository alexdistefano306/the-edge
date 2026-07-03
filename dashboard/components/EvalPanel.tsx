"use client";
import { useEffect, useState } from "react";
import type { EvalSummary, EvalGroup } from "@/lib/eval";
import { REVIEW_SAMPLE } from "@/lib/eval";
import { fmtPct } from "@/lib/format";

const fmtClv = (v: number | null) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}`);

function GroupRows({ title, groups }: { title: string; groups: Record<string, EvalGroup> }) {
  const entries = Object.entries(groups).filter(([, g]) => g.decided > 0)
    .sort((a, b) => b[1].decided - a[1].decided);
  if (entries.length === 0) return null;
  return (
    <div className="mb-3">
      <div className="mb-1 text-xs uppercase tracking-wide text-neutral-500">{title}</div>
      {entries.map(([k, g]) => (
        <div key={k} className="flex items-center justify-between border-b border-neutral-900 py-1">
          <span>{k}</span>
          <span className="text-neutral-400">
            {fmtPct(g.hitRate)} ({g.wins}/{g.decided})
            <span className="ml-3 text-neutral-500">CLV {fmtClv(g.avgClv)}</span>
          </span>
        </div>
      ))}
    </div>
  );
}

export function EvalPanel() {
  const [summary, setSummary] = useState<EvalSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/eval", { cache: "no-store" }).then((r) => r.json())
      .then((j) => { setSummary(j.summary ?? null); setError(j.error ?? null); })
      .catch((e) => setError(String(e)));
  }, []);

  if (error) return <div className="mt-4 rounded border border-red-900/50 bg-red-950/30 p-3 text-xs text-red-400">Eval failed to load: {error}</div>;
  if (!summary) return <div className="mt-4 text-sm text-neutral-600">Loading…</div>;

  return (
    <div className="mt-4 rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      {summary.reviewDue && (
        <div className="mb-3 rounded border border-amber-900/50 bg-amber-950/30 p-2 text-xs text-amber-300">
          Review due — {summary.decidedCurrentVersion} decided picks on {summary.currentVersion}. Bring this tab to a
          session, read the worst cohorts&apos; Reasoning cards, revise the skill, bump Model Version.
        </div>
      )}
      {summary.smallSample && (
        <div className="mb-3 text-xs text-neutral-600">
          Small sample ({summary.decided} decided &lt; {REVIEW_SAMPLE}) — patterns below are noise until proven otherwise.
        </div>
      )}

      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Decided" value={`${summary.decided} / ${summary.totalPicks}`} />
        <Tile label="Hit rate" value={summary.decided ? fmtPct(summary.hitRate) : "—"} />
        <Tile label="Blind proj. MAE" value={summary.blindMae != null ? `${summary.blindMae.toFixed(2)} (${summary.blindMaeCount})` : "—"} />
        <Tile label="Logging complete" value={summary.completeness ? fmtPct(summary.completeness.pct) : "—"}
          warn={summary.completeness != null && summary.completeness.pct < 1} />
      </div>

      {summary.completeness && summary.completeness.pct < 1 && (
        <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-300">
          Missing on v3.1+ picks: {Object.entries(summary.completeness.missing)
            .filter(([, n]) => n > 0).map(([k, n]) => `${k}: ${n}`).join(" · ")} — the skill skipped required fields.
        </div>
      )}

      {summary.skillModel && (
        <div className="mb-3 rounded border border-neutral-800 bg-neutral-900/50 p-2 text-xs">
          <span className="text-neutral-500">Skill vs model: </span>
          agree {fmtPct(summary.skillModel.agreeRate)} of {summary.skillModel.compared};
          on {summary.skillModel.disagreements} disagreements the skill won {summary.skillModel.skillRightOnDisagree}
          {summary.baselineCorrectRate != null && <> · baseline lean correct {fmtPct(summary.baselineCorrectRate)}</>}
        </div>
      )}

      <GroupRows title="By confidence" groups={summary.byConfidence} />
      <GroupRows title="By edge type" groups={summary.byEdgeType} />
      <GroupRows title="By key factor" groups={summary.byFactor} />
      <GroupRows title="By prop type" groups={summary.byPropType} />
      {summary.decided === 0 && <div className="text-neutral-600">No decided picks yet — this tab fills in as grading runs.</div>}
    </div>
  );
}

function Tile({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div>
      <div className={`text-lg font-medium ${warn ? "text-red-400" : "text-neutral-200"}`}>{value}</div>
    </div>
  );
}
