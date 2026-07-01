"use client";
import { useEffect, useMemo, useState } from "react";
import type { Prop } from "@/lib/types";
import type { SkillPick } from "@/lib/airtableServer";
import type { Platform, PlayType } from "@/lib/betTypes";
import { buildLegs, correlationGroups, allHitProb, slipEV, flexSlipEV, routePlan, kellyStake, offeredOn, antiCorrelatedPairs, type BuilderLeg } from "@/lib/slipBuilder";
import { multiplierFor, potentialPayout } from "@/lib/ledger";
import { fmtMoney, fmtSignedMoney, fmtPct } from "@/lib/format";

const PLATFORMS: Platform[] = ["PrizePicks", "Underdog", "Sleeper", "ParlayPlay", "Fliff", "Rebet", "Onyx"];

export function Builder({ boardProps, onSaved }: { boardProps: Prop[]; onSaved: () => void }) {
  const [picks, setPicks] = useState<SkillPick[]>([]);
  const [selected, setSelected] = useState<BuilderLeg[]>([]);
  const [platform, setPlatform] = useState<Platform>("Underdog");
  const [playType, setPlayType] = useState<PlayType>("Power");
  const [stake, setStake] = useState(20);
  const [haircut, setHaircut] = useState(0.9);
  const [bankroll, setBankroll] = useState(() => {
    if (typeof window === "undefined") return 1000;
    const v = Number(localStorage.getItem("edge.bankroll"));
    return Number.isFinite(v) && v > 0 ? v : 1000;
  });
  const [kellyFraction, setKellyFraction] = useState(0.25);
  const [saving, setSaving] = useState(false);
  const [picksError, setPicksError] = useState<string | null>(null);

  async function loadPicks() {
    try {
      const r = await fetch("/api/picks", { cache: "no-store" });
      const j = await r.json();
      setPicks(j.picks ?? []); setPicksError(j.error ?? null);
    } catch (e) { setPicksError(String(e)); }
  }
  useEffect(() => { void loadPicks(); }, []);
  useEffect(() => { localStorage.setItem("edge.bankroll", String(bankroll)); }, [bankroll]);

  const focus = useMemo(() => boardProps.filter((p) => p.in_focus), [boardProps]);
  const legs = useMemo(() => buildLegs(focus, picks), [focus, picks]);
  const pickable = useMemo(
    () => legs.filter((l) => !selected.some((s) => s.player === l.player && s.prop_type === l.prop_type && s.line === l.line)),
    [legs, selected]);
  const unlogged = useMemo(() => legs.filter((l) => !l.hasLoggedPick), [legs]);

  const corr = useMemo(() => correlationGroups(selected), [selected]);
  const corrKeys = useMemo(() => new Set(corr.flat().map((l) => l.player + l.prop_type)), [corr]);
  const anti = useMemo(() => antiCorrelatedPairs(selected), [selected]);
  const multiplier = useMemo(() => {
    if (selected.length === 0) return 0;
    try { return multiplierFor(platform, playType, selected.length, selected.map((l) => l.byPlatform[platform]?.multiplier ?? 1), selected[0]?.american ?? null); }
    catch { return 0; }
  }, [platform, playType, selected]);
  const winP = useMemo(() => allHitProb(selected, haircut), [selected, haircut]);
  const ev = multiplier <= 0 ? 0
    : playType === "Flex"
      ? flexSlipEV(platform, stake, multiplier, selected.map((l) => l.prob),
                   selected.map((l) => l.byPlatform[platform]?.multiplier ?? 1))
      : slipEV(stake, multiplier, winP);
  const suggested = multiplier > 0 ? kellyStake(winP, multiplier, bankroll, kellyFraction) : 0;
  const route = useMemo(() => routePlan(selected), [selected]);
  const notOnPlatform = useMemo(() => selected.filter((l) => !offeredOn(l, platform)), [selected, platform]);

  function add(l: BuilderLeg) { setSelected([...selected, l]); }
  function remove(i: number) { setSelected(selected.filter((_, idx) => idx !== i)); }

  async function save() {
    setSaving(true);
    try {
      const res = await fetch("/api/bets", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ platform, play_type: playType, stake,
          legs: selected.map((l) => ({ player: l.player, team: l.team, prop_type: l.prop_type, line: l.line,
            side: l.side, american: l.american, multiplier: l.byPlatform[platform]?.multiplier ?? 1, edge: l.byPlatform[platform]?.edge ?? null })) }) });
      if (res.ok) { setSelected([]); onSaved(); }
    } finally { setSaving(false); }
  }

  return (
    <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
      <div className="rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <select value={platform} onChange={(e) => setPlatform(e.target.value as Platform)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
            {PLATFORMS.map((p) => <option key={p}>{p}</option>)}
          </select>
          <select value={playType} onChange={(e) => setPlayType(e.target.value as PlayType)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
            <option>Power</option><option>Flex</option>
          </select>
          <label className="flex items-center gap-1"><span className="text-neutral-500">$</span>
            <input type="number" min={1} value={stake} onChange={(e) => setStake(Number(e.target.value))} className="w-20 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" /></label>
          <label className="flex items-center gap-1 text-neutral-500">corr
            <input type="number" step={0.05} min={0} max={1} value={haircut} onChange={(e) => setHaircut(Number(e.target.value))} className="w-16 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" /></label>
          <label className="flex items-center gap-1 text-neutral-500">bank $
            <input type="number" min={0} step={50} value={bankroll} onChange={(e) => setBankroll(Number(e.target.value))} className="w-24 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" /></label>
          <select value={kellyFraction} onChange={(e) => setKellyFraction(Number(e.target.value))} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1" title="Kelly fraction">
            <option value={0.25}>¼ Kelly</option><option value={0.5}>½ Kelly</option>
          </select>
        </div>

        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Slip ({selected.length})</div>
        {selected.length === 0 && <div className="text-neutral-600">Add legs from your focus picks below.</div>}
        {selected.map((l, i) => (
          <div key={i} className="flex items-center justify-between border-b border-neutral-900 py-1">
            <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}
              <span className="ml-2 text-neutral-500">{l.confidence != null ? `${l.confidence}%` : "no pick"}</span>
              <BetTag status={l.bet_status} />
              {corrKeys.has(l.player + l.prop_type) && <span className="ml-2 text-amber-400" title="same-game leg">corr</span>}
              {l.sideMismatch && <span className="ml-2 text-amber-400" title="skill called the opposite side of the board lean — platform odds shown are for the board's side; verify at the book">side≠board</span>}
              <span className="ml-2 text-neutral-600">best: {l.bestPlatform}</span>
            </span>
            <button onClick={() => remove(i)} className="text-neutral-500 hover:text-red-400">×</button>
          </div>
        ))}

        <div className="mt-3 max-h-72 overflow-y-auto">
          <div className="mb-1 flex items-center justify-between">
            <span className="text-xs uppercase tracking-wide text-neutral-500">Focus picks</span>
            <button onClick={() => void loadPicks()} className="text-xs text-neutral-500 hover:text-neutral-300">refresh picks</button>
          </div>
          {picksError && <div className="mb-1 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">picks failed to load: {picksError}</div>}
          {pickable.map((l) => {
            const ok = offeredOn(l, platform);
            return (
              <button key={l.player + l.prop_type + l.line} onClick={() => ok && add(l)} disabled={!ok}
                className={`flex w-full items-center justify-between border-b border-neutral-900 py-1 text-left ${ok ? "hover:bg-neutral-900" : "opacity-40 cursor-not-allowed"}`}>
                <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}<BetTag status={l.bet_status} />
                  {l.sideMismatch && <span className="ml-2 text-amber-400" title="skill called the opposite side of the board lean — platform odds shown are for the board's side; verify at the book">side≠board</span>}
                  {!ok && <span className="ml-2 text-[10px] uppercase text-neutral-600">not on {platform}</span>}
                </span>
                <span className="text-neutral-500">{l.confidence != null ? `${l.confidence}%` : "—"} · {l.bestPlatform}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
        <div className="mb-3 grid grid-cols-2 gap-3">
          <Stat label="Win prob (shrunk)" value={fmtPct(selected.length ? winP : null)} />
          <Stat label="Multiplier" value={multiplier > 0 ? `${multiplier.toFixed(2)}×` : "—"} />
          <Stat label="Payout" value={fmtMoney(multiplier > 0 ? potentialPayout(stake, multiplier) : null)} />
          <Stat label={playType === "Flex" ? "EV (tiers, indep.)" : "EV (info)"} value={selected.length ? fmtSignedMoney(ev) : "—"} accent={ev >= 0 ? "pos" : "neg"} />
        </div>
        {selected.length > 0 && playType !== "Flex" && (
          <div className="mb-3 flex items-center justify-between text-xs">
            <span className="text-neutral-500" title="suggested — only as good as the win prob">
              {kellyFraction === 0.5 ? "½" : "¼"} Kelly stake: <span className="text-neutral-200">{fmtMoney(suggested)}</span>
            </span>
            <button onClick={() => setStake(Math.max(1, Math.round(suggested)))} className="rounded border border-neutral-700 px-2 py-0.5 text-neutral-300 hover:bg-neutral-800">use</button>
          </div>
        )}
        {selected.length > 0 && playType === "Flex" && (
          <div className="mb-3 text-xs text-neutral-600">Kelly sizing is Power/single-only — Flex tiers need a multi-outcome Kelly.</div>
        )}
        {corr.length > 0 && <div className="mb-3 rounded border border-amber-900/50 bg-amber-950/30 p-2 text-xs text-amber-300">
          {corr.length} same-game group{corr.length > 1 ? "s" : ""} — win prob haircut applied. Correlated legs share game risk.
        </div>}
        {anti.length > 0 && <div className="mb-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-300">
          {anti.map(([a, b]) => `${a.player} K-over pulls against ${b.player} ${b.prop_type}-over`).join(" · ")} — these legs fight each other.
        </div>}
        <div className="mb-2 text-xs uppercase tracking-wide text-neutral-500">Routing</div>
        {Object.entries(route.byBook).map(([book, ls]) => (
          <div key={book} className="border-b border-neutral-900 py-1">{book}: {ls.length} leg{ls.length > 1 ? "s" : ""} ({ls.map((l) => l.player.split(" ").slice(-1)).join(", ")})</div>
        ))}
        {route.singles.length > 0 && <div className="py-1 text-emerald-400">Better as singles: {route.singles.map((l) => `${l.player.split(" ").slice(-1)} (${l.bestPlatform})`).join(", ")}</div>}
        {unlogged.length > 0 && <div className="mt-3 text-xs text-neutral-600">{unlogged.length} focus prop{unlogged.length > 1 ? "s" : ""} with no logged pick — run through the skill.</div>}
        {notOnPlatform.length > 0 && <div className="mt-3 rounded border border-red-900/50 bg-red-950/30 p-2 text-xs text-red-400">
          Not offered on {platform}: {notOnPlatform.map((l) => l.player).join(", ")} — switch platform or remove.
        </div>}
        <button disabled={saving || selected.length === 0 || notOnPlatform.length > 0} onClick={save} className="mt-4 w-full rounded bg-emerald-700 px-3 py-2 font-medium text-white disabled:opacity-40">
          {saving ? "Saving…" : "Send to Ledger"}
        </button>
      </div>
    </div>
  );
}

function BetTag({ status }: { status: string | null }) {
  if (!status) return null;
  const s = status.toUpperCase();
  const cls = s.includes("STRONG") ? "text-emerald-400" : s.includes("NO") ? "text-neutral-600" : "text-emerald-300";
  return <span className={`ml-2 text-[10px] uppercase tracking-wide ${cls}`} title="skill bet status">{status}</span>;
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: "pos" | "neg" }) {
  const color = accent === "pos" ? "text-emerald-400" : accent === "neg" ? "text-red-400" : "text-neutral-200";
  return <div><div className="text-xs uppercase tracking-wide text-neutral-500">{label}</div><div className={`text-lg font-medium ${color}`}>{value}</div></div>;
}
