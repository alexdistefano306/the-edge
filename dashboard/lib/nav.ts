// Feed-workspace navigation, synced to the URL hash so views are linkable and
// survive reloads. `sub` only applies inside the Reasoning workspace.
export type Feed = "reasoning" | "market" | "discrepancy" | "live" | "ledger" | "eval";
export type ReasoningSub = "focus" | "board" | "builder";
export interface NavState { feed: Feed; sub: ReasoningSub; }

const FEEDS: Feed[] = ["reasoning", "market", "discrepancy", "live", "ledger", "eval"];
const SUBS: ReasoningSub[] = ["focus", "board", "builder"];

export const DEFAULT_NAV: NavState = { feed: "reasoning", sub: "focus" };

export function parseHash(hash: string): NavState {
  const [feedRaw, subRaw] = hash.replace(/^#/, "").split("/");
  const feed = FEEDS.includes(feedRaw as Feed) ? (feedRaw as Feed) : "reasoning";
  const sub = feed === "reasoning" && SUBS.includes(subRaw as ReasoningSub)
    ? (subRaw as ReasoningSub) : "focus";
  return { feed, sub };
}

export function toHash(nav: NavState): string {
  return nav.feed === "reasoning" ? `#reasoning/${nav.sub}` : `#${nav.feed}`;
}
