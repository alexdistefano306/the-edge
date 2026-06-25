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
    multiplier: e.best.multiplier,
    edge: e.best.edge,
  };
}
