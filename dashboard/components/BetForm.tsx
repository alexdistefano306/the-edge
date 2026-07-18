"use client";
import { useMemo, useState } from "react";
import type { Prop } from "@/lib/types";
import type { Leg, Platform, PlayType, FeedTag } from "@/lib/betTypes";
import { legFromProp } from "@/lib/legFromProp";
import { multiplierFor, potentialPayout } from "@/lib/ledger";
import { fmtMoney } from "@/lib/format";

const PLATFORMS: Platform[] = ["PrizePicks", "Underdog", "Sleeper", "ParlayPlay", "Fliff", "Rebet", "Onyx"];

export function BetForm({ boardProps, onSaved }: { boardProps: Prop[]; onSaved: () => void }) {
  const [legs, setLegs] = useState<Leg[]>([]);
  const [platform, setPlatform] = useState<Platform>("Underdog");
  const [playType, setPlayType] = useState<PlayType>("Power");
  const [feed, setFeed] = useState<FeedTag>("reasoning");
  const [stake, setStake] = useState<number>(20);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const pickable = useMemo(
    () => boardProps.filter((p) => p.edge?.best).slice(0, 60),
    [boardProps],
  );
  const multiplier = useMemo(() => {
    if (legs.length === 0) return 0;
    try {
      return multiplierFor(platform, playType, legs.length, legs.map((l) => l.multiplier), legs[0]?.american ?? null);
    } catch {
      return 0;
    }
  }, [platform, playType, legs]);

  function addLeg(p: Prop) {
    const leg = legFromProp(p);
    if (leg && !legs.some((l) => l.player === leg.player && l.prop_type === leg.prop_type && l.line === leg.line)) {
      setLegs([...legs, leg]);
    }
  }
  function removeLeg(i: number) { setLegs(legs.filter((_, idx) => idx !== i)); }

  async function save() {
    setSaving(true); setError(null);
    try {
      const res = await fetch("/api/bets", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ platform, play_type: playType, feed, stake, legs }),
      });
      if (!res.ok) throw new Error((await res.json()).error ?? `HTTP ${res.status}`);
      setLegs([]); setStake(20); onSaved();
    } catch (e) {
      setError(String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="rounded border border-neutral-800 bg-neutral-950 p-4 text-sm">
      <div className="mb-3 font-medium text-neutral-200">New slip</div>

      <div className="mb-3 flex flex-wrap gap-2">
        <select value={platform} onChange={(e) => setPlatform(e.target.value as Platform)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
          {PLATFORMS.map((p) => <option key={p}>{p}</option>)}
        </select>
        <select value={playType} onChange={(e) => setPlayType(e.target.value as PlayType)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
          <option>Power</option><option>Flex</option>
        </select>
        <select value={feed} onChange={(e) => setFeed(e.target.value as FeedTag)} className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1">
          <option value="reasoning">reasoning</option>
          <option value="market-ev">market-ev</option>
          <option value="live-ev">live-ev</option>
        </select>
        <label className="flex items-center gap-1">
          <span className="text-neutral-500">$</span>
          <input type="number" min={1} value={stake} onChange={(e) => setStake(Number(e.target.value))} className="w-20 rounded border border-neutral-700 bg-neutral-900 px-2 py-1" />
        </label>
      </div>

      <div className="mb-3">
        <div className="mb-1 text-xs uppercase tracking-wide text-neutral-500">Legs ({legs.length})</div>
        {legs.length === 0 && <div className="text-neutral-600">Click props below to add legs.</div>}
        {legs.map((l, i) => (
          <div key={i} className="flex items-center justify-between border-b border-neutral-900 py-1">
            <span>{l.player} {l.prop_type} {l.side === "over" ? "o" : "u"}{l.line}</span>
            <button onClick={() => removeLeg(i)} className="text-neutral-500 hover:text-red-400">×</button>
          </div>
        ))}
      </div>

      <div className="mb-3 flex items-center justify-between border-t border-neutral-800 pt-2">
        <span className="text-neutral-400">{multiplier.toFixed(2)}× · payout {fmtMoney(multiplier > 0 ? potentialPayout(stake, multiplier) : null)}</span>
        <button disabled={saving || legs.length === 0} onClick={save}
          className="rounded bg-emerald-700 px-3 py-1 font-medium text-white disabled:opacity-40">
          {saving ? "Saving…" : "Save slip"}
        </button>
      </div>
      {error && <div className="text-xs text-red-400">{error}</div>}

      <div className="mt-3 max-h-64 overflow-y-auto">
        <div className="mb-1 text-xs uppercase tracking-wide text-neutral-500">Add from board</div>
        {pickable.map((p) => (
          <button key={p.id} onClick={() => addLeg(p)} className="flex w-full items-center justify-between border-b border-neutral-900 py-1 text-left hover:bg-neutral-900">
            <span>{p.player} {p.prop_type} {p.edge!.side === "over" ? "o" : "u"}{p.line}</span>
            <span className="text-neutral-500">{(p.edge!.best!.multiplier ?? 1).toFixed(2)}×</span>
          </button>
        ))}
      </div>
    </div>
  );
}
