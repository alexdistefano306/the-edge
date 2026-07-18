import type { Prop } from "./types";
import type { Leg } from "./betTypes";

export function legFromProp(p: Prop): Leg | null {
  const e = p.edge;
  if (!e || !e.best) return null;
  return {
    player: p.player,
    team: p.team,
    prop_type: p.prop_type,
    line: p.line,
    side: e.side,
    american: e.best.american,
    // sportsbook-app legs price via `american` and carry no payout multiplier —
    // 1.0 is the neutral leg weight the slip math expects for those
    multiplier: e.best.multiplier ?? 1,
    edge: e.best.edge,
  };
}
