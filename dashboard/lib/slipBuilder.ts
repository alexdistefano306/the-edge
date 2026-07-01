import type { Prop, PlatformEdge } from "./types";
import type { SkillPick } from "./airtableServer";
import { flexReturnMultiplier } from "./ledger";
import type { Platform } from "./betTypes";

export interface BuilderLeg {
  player: string;
  team: string | null;
  opponent: string | null;
  prop_type: string;
  line: number;
  side: "over" | "under";
  confidence: number | null;      // skill Confidence % (null if no logged pick)
  bet_status: string | null;      // STRONG BET / BET / NO BET (null if no logged pick)
  prob: number;                   // P(hit) in [0,1]
  hasLoggedPick: boolean;
  sideMismatch: boolean;          // logged pick's direction contradicts the board lean
  byPlatform: Record<string, PlatformEdge>;
  bestPlatform: string | null;
  american: number | null;
}

// Join on player + prop_type only — NOT the line. The skill reasons blind and reveals its
// own line, which is independently sourced and can differ from the board's; a player rarely
// has two same-type props on one slate. (Date scoping happens in the /api/picks route.)
const pickKey = (player: string, prop_type: string) =>
  `${player.toLowerCase().trim()}|${prop_type.toLowerCase().trim()}`;

/** Shrink a probability toward a coin flip. Skill confidence and the model's my_p are
 * uncalibrated until the graduation bar (50 decided picks, edge/calibrate.py) — feeding
 * them raw into Kelly/EV systematically overbets. Retire or retune once the reliability
 * curve (calibrate.py by_confidence) validates them. */
export const CONFIDENCE_SHRINK = 0.6;
export function shrinkProb(p: number, shrink = CONFIDENCE_SHRINK): number {
  return 0.5 + (p - 0.5) * shrink;
}

export function buildLegs(props: Prop[], picks: SkillPick[]): BuilderLeg[] {
  const byKey = new Map(picks.map((p) => [pickKey(p.player, p.prop_type), p]));
  const legs: BuilderLeg[] = [];
  for (const p of props) {
    const e = p.edge;
    if (!e || !e.best) continue;
    const pk = byKey.get(pickKey(p.player, p.prop_type));
    const confidence = pk?.confidence ?? null;
    // The skill's reasoning is the selector: a logged pick's direction and revealed line
    // override the board lean/line (the revealed line is the one actually bet and settled).
    const side = pk ? pk.direction : e.side;
    const line = pk && pk.line > 0 ? pk.line : p.line;
    const sideMismatch = pk != null && pk.direction !== e.side;
    // e.my_p is already the probability of e.side; prob_over is the OVER prob and is
    // wrong for under-lean legs.
    const prob = shrinkProb(confidence != null ? confidence / 100 : e.my_p);
    legs.push({
      player: p.player, team: p.team, opponent: p.opponent,
      prop_type: p.prop_type, line, side,
      confidence, bet_status: pk?.bet_status ?? null, prob, hasLoggedPick: pk != null, sideMismatch,
      byPlatform: e.by_platform, bestPlatform: e.best.platform, american: e.best.american,
    });
  }
  return legs;
}

export function gameKey(leg: { team: string | null; opponent: string | null }): string {
  return [leg.team ?? "?", leg.opponent ?? "?"].map((s) => s.toUpperCase()).sort().join("@");
}

export function correlationGroups(legs: BuilderLeg[]): BuilderLeg[][] {
  const by = new Map<string, BuilderLeg[]>();
  for (const l of legs) {
    const k = gameKey(l);
    (by.get(k) ?? by.set(k, []).get(k)!).push(l);
  }
  return [...by.values()].filter((g) => g.length >= 2);
}

/** Correlation-adjusted joint hit probability. Structure-aware approximation, not a
 * fitted joint model: within each same-game group, same-TEAM legs share offense/pitcher
 * outcomes (full `haircut` per extra leg) while cross-team legs share only game
 * environment (half-strength haircut per extra team). */
export function allHitProb(legs: BuilderLeg[], haircut = 0.9): number {
  let p = legs.reduce((acc, l) => acc * l.prob, 1);
  const light = 1 - (1 - haircut) / 2;
  for (const group of correlationGroups(legs)) {
    const byTeam = new Map<string, number>();
    for (const l of group) {
      const t = (l.team ?? "?").toUpperCase();
      byTeam.set(t, (byTeam.get(t) ?? 0) + 1);
    }
    for (const n of byTeam.values()) p *= Math.pow(haircut, n - 1); // same-team stack
    p *= Math.pow(light, byTeam.size - 1);                          // cross-team, same game
  }
  return p;
}

/** Pairs that pull AGAINST each other: a pitcher's Strikeouts over needs the opposing
 * lineup to make outs at the plate, which fights that lineup's hitter overs. The haircut
 * model can't express negative correlation, so surface these for the user instead. */
export function antiCorrelatedPairs(legs: BuilderLeg[]): [BuilderLeg, BuilderLeg][] {
  const out: [BuilderLeg, BuilderLeg][] = [];
  for (const a of legs) {
    if (a.prop_type !== "Strikeouts" || a.side !== "over") continue;
    for (const b of legs) {
      if (b.prop_type === "Strikeouts" || b.side !== "over") continue;
      if (a.opponent && b.team && a.opponent.toUpperCase() === b.team.toUpperCase()
          && gameKey(a) === gameKey(b)) out.push([a, b]);
    }
  }
  return out;
}

export function slipEV(stake: number, multiplier: number, allHit: number): number {
  return allHit * (stake * multiplier) - stake;
}

/** Exact Flex EV by enumerating all 2^n outcomes against the partial-payout tiers.
 * Assumes independent legs — the correlation haircut is not applied here (a haircut on
 * the all-hit prob has no defined redistribution across tiers). n <= 8, so <= 256 terms. */
export function flexSlipEV(
  platform: Platform, stake: number, entryMultiplier: number,
  probs: number[], legMultipliers: number[],
): number {
  const n = probs.length;
  let expectedReturn = 0;
  for (let mask = 0; mask < 1 << n; mask++) {
    let pOutcome = 1, hits = 0, surviving = 1;
    for (let i = 0; i < n; i++) {
      const hit = ((mask >> i) & 1) === 1;
      pOutcome *= hit ? probs[i] : 1 - probs[i];
      if (hit) { hits++; surviving *= legMultipliers[i] || 1; }
    }
    const mult = hits === n ? entryMultiplier
      : flexReturnMultiplier(platform, n, hits, surviving) ?? 0;
    expectedReturn += pOutcome * mult;
  }
  return stake * expectedReturn - stake;
}

/** Fractional-Kelly suggested stake. `f* = p − (1−p)/b` where b = multiplier − 1; stake =
 * bankroll × fraction × max(0, f*). Returns 0 for a non-positive edge or multiplier ≤ 1.
 * Only as good as `winProb` — informational until calibration validates the model. */
export function kellyStake(winProb: number, multiplier: number, bankroll: number, fraction: number): number {
  const b = multiplier - 1;
  if (b <= 0) return 0;
  const f = winProb - (1 - winProb) / b;
  return f > 0 ? bankroll * fraction * f : 0;
}

export const SINGLE_BET_BOOKS = new Set(["Fliff", "Rebet", "Onyx"]);

export function bestBook(leg: BuilderLeg): string | null {
  return leg.bestPlatform;
}

/** Whether this leg has pricing on the given platform (byPlatform holds only the
 * platforms that actually offer the prop). */
export function offeredOn(leg: BuilderLeg, platform: string): boolean {
  return leg.byPlatform[platform] != null;
}

export interface RoutePlan {
  byBook: Record<string, BuilderLeg[]>;   // legs grouped by best DFS book
  singles: BuilderLeg[];                   // legs whose best book is a single-bet book
}

export function routePlan(legs: BuilderLeg[]): RoutePlan {
  const byBook: Record<string, BuilderLeg[]> = {};
  const singles: BuilderLeg[] = [];
  for (const l of legs) {
    const book = bestBook(l);
    if (book && SINGLE_BET_BOOKS.has(book)) { singles.push(l); continue; }
    const key = book ?? "Unknown";
    (byBook[key] ??= []).push(l);
  }
  return { byBook, singles };
}
