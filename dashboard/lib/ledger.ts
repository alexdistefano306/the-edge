import type { Platform, PlayType, SlipResult, Slip } from "./betTypes";

export const PRIZEPICKS_POWER: Record<number, number> = { 2: 3, 3: 6, 4: 10, 5: 20, 6: 25 };
export const PRIZEPICKS_FLEX: Record<number, number> = { 3: 3, 4: 6, 5: 10, 6: 12.5 };
export const UNDERDOG_STANDARD: Record<number, number> = { 2: 3.5, 3: 6.5, 4: 10, 5: 20, 6: 35, 7: 65, 8: 120 };
export const UNDERDOG_FLEX_0: Record<number, number> = { 3: 3.25, 4: 6, 5: 10, 6: 25, 7: 40, 8: 80 };

function platformKind(platform: Platform): "pp" | "ud" | "single" {
  const n = String(platform).toLowerCase();
  if (n.includes("prizepicks")) return "pp";
  if (n.includes("underdog")) return "ud";
  return "single";
}

export function americanToDecimal(american: number): number {
  return 1 + (american < 0 ? 100 / -american : american / 100);
}

export function multiplierFor(
  platform: Platform, playType: PlayType, size: number,
  legMultipliers: number[], american: number | null = null,
): number {
  const kind = platformKind(platform);
  if (kind === "single") return americanToDecimal(american ?? -110);
  const flex = playType === "Flex";
  if (kind === "pp") {
    const base = (flex ? PRIZEPICKS_FLEX : PRIZEPICKS_POWER)[size];
    if (base === undefined) throw new Error(`no PP ${playType} payout for size ${size}`);
    return base;
  }
  const base = (flex ? UNDERDOG_FLEX_0 : UNDERDOG_STANDARD)[size];
  if (base === undefined) throw new Error(`no UD ${playType} payout for size ${size}`);
  return legMultipliers.reduce((acc, m) => acc * m, base);
}

export function potentialPayout(stake: number, multiplier: number): number {
  return stake * multiplier;
}

export function plForResult(
  result: SlipResult, stake: number, multiplier: number, manualPl: number | null,
): number {
  if (result === "Win") return stake * multiplier - stake;
  if (result === "Loss") return -stake;
  if (result === "Partial") return manualPl ?? 0;
  return 0; // Pending
}

export interface LedgerSummary {
  pl: number; staked: number; roi: number;
  wins: number; losses: number; partials: number; pending: number;
}

export function summarizeLedger(slips: Slip[]): LedgerSummary {
  let pl = 0, staked = 0, wins = 0, losses = 0, partials = 0, pending = 0;
  for (const s of slips) {
    if (s.result === "Pending") { pending++; continue; }
    pl += s.actual_pl;
    staked += s.stake;
    if (s.result === "Win") wins++;
    else if (s.result === "Loss") losses++;
    else if (s.result === "Partial") partials++;
  }
  return { pl, staked, roi: staked > 0 ? pl / staked : 0, wins, losses, partials, pending };
}
