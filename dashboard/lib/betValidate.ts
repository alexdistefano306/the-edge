import type { Slip, SlipResult, Platform, PlayType, Leg, FeedTag } from "./betTypes";
import { multiplierFor, potentialPayout, plForResult } from "./ledger";
import { etDateString } from "./dates";

const PLATFORMS: Platform[] = ["PrizePicks", "Underdog", "Sleeper", "ParlayPlay", "Fliff", "Rebet", "Onyx"];
const PLAY_TYPES: PlayType[] = ["Power", "Flex"];
const RESULTS: SlipResult[] = ["Pending", "Win", "Partial", "Loss"];

function num(v: unknown, name: string): number {
  const n = Number(v);
  if (!Number.isFinite(n)) throw new Error(`invalid ${name}`);
  return n;
}

export function buildSlipFromInput(input: Record<string, unknown>): Slip {
  const platform = input.platform as Platform;
  if (!PLATFORMS.includes(platform)) throw new Error(`unknown platform: ${String(input.platform)}`);
  const play_type = (input.play_type as PlayType) ?? "Power";
  if (!PLAY_TYPES.includes(play_type)) throw new Error(`unknown play_type`);
  const legsIn = Array.isArray(input.legs) ? (input.legs as Record<string, unknown>[]) : [];
  if (legsIn.length === 0) throw new Error("at least one leg required");
  const legs: Leg[] = legsIn.map((l) => ({
    player: String(l.player ?? ""),
    team: l.team === undefined ? null : (l.team as string | null),
    prop_type: String(l.prop_type ?? ""),
    line: num(l.line, "line"),
    side: l.side === "under" ? "under" : "over",
    american: l.american === null || l.american === undefined ? null : num(l.american, "american"),
    multiplier: l.multiplier === undefined ? 1 : num(l.multiplier, "multiplier"),
    edge: l.edge === null || l.edge === undefined ? null : num(l.edge, "edge"),
  }));
  const stake = num(input.stake, "stake");
  if (stake <= 0) throw new Error("stake must be positive");
  const size = legs.length;
  const firstAmerican = legs[0]?.american ?? null;
  const multiplier = multiplierFor(platform, play_type, size, legs.map((l) => l.multiplier), firstAmerican);
  return {
    date: String(input.date ?? etDateString()),
    platform, play_type, size, legs, stake,
    multiplier, potential_payout: potentialPayout(stake, multiplier),
    result: "Pending", hits: null, actual_pl: 0, settled_by: null,
    feed: (["reasoning", "market-ev", "live-ev"] as const).includes(input.feed as FeedTag)
      ? (input.feed as FeedTag) : "reasoning",
    notes: String(input.notes ?? ""),
  };
}

export interface PatchOut {
  result: SlipResult; hits: number | null; actual_pl: number; settled_by: "manual";
}

export function validatePatch(
  input: Record<string, unknown>, slip: { stake: number; multiplier: number },
): PatchOut {
  const result = input.result as SlipResult;
  if (!RESULTS.includes(result)) throw new Error(`unknown result: ${String(input.result)}`);
  const manual = input.actual_pl === undefined || input.actual_pl === null ? null : Number(input.actual_pl);
  const actual_pl = plForResult(result, slip.stake, slip.multiplier, manual);
  const hits = input.hits === undefined || input.hits === null ? null : Number(input.hits);
  return { result, hits, actual_pl, settled_by: "manual" };
}
