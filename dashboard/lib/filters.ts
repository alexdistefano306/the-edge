import type { Prop } from "./types";

export interface FilterState {
  book: string | null;
  propType: string | null;
  team: string | null;
  query: string;
  ratedOnly: boolean;
}

export const EMPTY_FILTERS: FilterState = {
  book: null, propType: null, team: null, query: "", ratedOnly: false,
};

export function filterProps(props: Prop[], f: FilterState): Prop[] {
  const q = f.query.trim().toLowerCase();
  return props.filter((p) => {
    if (f.book && p.book !== f.book) return false;
    if (f.propType && p.prop_type !== f.propType) return false;
    if (f.team && p.team !== f.team) return false;
    if (f.ratedOnly && !p.projectable) return false;
    if (q && !p.player.toLowerCase().includes(q)) return false;
    return true;
  });
}

export type SortKey = "rank" | "prob_over";

export function sortProps(props: Prop[], key: SortKey): Prop[] {
  const arr = [...props];
  if (key === "prob_over") {
    arr.sort((a, b) => (b.projection?.prob_over ?? -1) - (a.projection?.prob_over ?? -1));
  } else {
    arr.sort((a, b) => (a.rank ?? Infinity) - (b.rank ?? Infinity));
  }
  return arr;
}
