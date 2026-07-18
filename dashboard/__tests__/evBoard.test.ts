import { describe, it, expect } from "vitest";
import {
  EV_HIGHLIGHT, LINE_GAP_HIGHLIGHT, bestBetScore, evSlipProb, isEdgedRow, isHighlighted, isHotRow, isNearMissRow,
  leaguesPresent, rankEdged, rowKey, rowLeague, samePlatform, tierLabel,
} from "@/lib/evBoard";
import type { EvRow } from "@/lib/evBoard";

const row = (p: number, platform = "Underdog", league?: string): EvRow => ({
  player: "A", prop_type: "Hits", line: 1.5, side: "over", dfs_platform: platform,
  dfs_breakeven: 0.53, consensus_p: p, market_edge: p - 0.53, books: ["dk"],
  line_match: true, book_line: 1.5, league,
});

const gapRow = (edge: number): EvRow => ({
  player: "A", prop_type: "Hits", line: 2.5, side: "over", dfs_platform: "Underdog",
  dfs_breakeven: 0.53, consensus_p: 0.53 + edge, market_edge: edge, books: ["pinnacle"],
  line_match: false, book_line: 1.5, line_gap: true, translation: "two-point-normal",
});

const informationalRow: EvRow = {
  player: "B", prop_type: "Hits", line: 2.5, side: null, dfs_platform: "PrizePicks",
  dfs_breakeven: null, consensus_p: null, market_edge: null, books: ["dk"],
  line_match: false, book_line: 1.5,
};

describe("EV slip math", () => {
  it("slip win probability is the product of consensus probabilities", () => {
    expect(evSlipProb([row(0.6), row(0.55)])).toBeCloseTo(0.33, 6);
  });
  it("samePlatform guards mixed-platform slips", () => {
    expect(samePlatform([row(0.6), row(0.55)])).toBe(true);
    expect(samePlatform([row(0.6), row(0.55, "PrizePicks")])).toBe(false);
  });
});

describe("league derivation", () => {
  it("rowLeague defaults missing league to mlb for pre-v2 boards", () => {
    expect(rowLeague(row(0.6))).toBe("mlb");
    expect(rowLeague(row(0.6, "Underdog", "wnba"))).toBe("wnba");
  });
  it("leaguesPresent dedupes and orders mlb, wnba, tennis first", () => {
    const rows = [row(0.6, "Underdog", "tennis"), row(0.55, "Underdog", "mlb"), row(0.5, "Underdog", "wnba"), row(0.5, "Underdog", "mlb")];
    expect(leaguesPresent(rows)).toEqual(["mlb", "wnba", "tennis"]);
  });
  it("leaguesPresent treats league-less rows as mlb and single-league boards collapse to one entry", () => {
    expect(leaguesPresent([row(0.6), row(0.55, "Underdog", "mlb")])).toEqual(["mlb"]);
  });
  it("leaguesPresent sorts unknown future leagues alphabetically after the known ones", () => {
    expect(leaguesPresent([row(0.6, "Underdog", "nhl"), row(0.6, "Underdog", "mlb"), row(0.6, "Underdog", "xyz")]))
      .toEqual(["mlb", "nhl", "xyz"]);
  });
});

describe("line-gap and one-sided row classes", () => {
  it("isEdgedRow accepts exact matches and line-gap rows, rejects informational rows", () => {
    expect(isEdgedRow(row(0.6))).toBe(true);
    expect(isEdgedRow(gapRow(0.06))).toBe(true);
    expect(isEdgedRow(informationalRow)).toBe(false);
  });

  it("isNearMissRow keeps only rows that are neither exact nor gap-priced", () => {
    expect(isNearMissRow(informationalRow)).toBe(true);
    expect(isNearMissRow(row(0.6))).toBe(false);
    expect(isNearMissRow(gapRow(0.06))).toBe(false);
  });

  it("isHotRow uses EV_HIGHLIGHT for exact-match rows", () => {
    expect(isHotRow(row(0.53 + EV_HIGHLIGHT))).toBe(true);
    expect(isHotRow(row(0.53 + EV_HIGHLIGHT - 0.01))).toBe(false);
  });

  it("isHotRow holds line_gap rows to the higher LINE_GAP_HIGHLIGHT bar", () => {
    expect(isHotRow(gapRow(EV_HIGHLIGHT))).toBe(false);   // clears EV_HIGHLIGHT but not the gap bar
    expect(isHotRow(gapRow(LINE_GAP_HIGHLIGHT))).toBe(true);
    expect(isHotRow(gapRow(LINE_GAP_HIGHLIGHT - 0.01))).toBe(false);
  });

  it("rowKey distinguishes a line-gap row from an exact-match row at the same player+prop+line+side", () => {
    const exact = row(0.6);
    const gap = { ...gapRow(0.06), line: exact.line, side: exact.side, league: exact.league };
    expect(rowKey(exact)).not.toBe(rowKey(gap));
  });

  it("rowKey is stable for the same row", () => {
    expect(rowKey(row(0.6))).toBe(rowKey(row(0.6)));
  });
});

describe("best-bet ranking", () => {
  it("orders same-tier rows by edge, highest first", () => {
    const ranked = rankEdged([row(0.56), row(0.62), row(0.58)]);
    expect(ranked.map((r) => r.consensus_p)).toEqual([0.62, 0.58, 0.56]);
  });

  it("demotes a translated line-gap row below an equal-edge sharp row", () => {
    const sharp = row(0.53 + 0.08);             // +8pt sharp exact
    const gap = gapRow(0.08);                    // +8pt translated (higher floor)
    expect(bestBetScore(sharp)).toBeGreaterThan(bestBetScore(gap));
    expect(rankEdged([gap, sharp])[0]).toBe(sharp);
  });

  it("penalizes wide-sigma discrepancy rows so a smaller-gap edge can outrank a bigger raw one", () => {
    const wide: EvRow = { ...gapRow(0.14), discrepancy: true, gap: 12, gap_sigma: 3.5 };
    const tight: EvRow = { ...gapRow(0.12), discrepancy: true, gap: 4, gap_sigma: 1.1 };
    // raw edge favors `wide` (+14 vs +12) but the 3.5σ penalty pushes `tight` ahead
    expect(bestBetScore(tight)).toBeGreaterThan(bestBetScore(wide));
  });

  it("drops null-edge informational rows out of the ranked list", () => {
    expect(rankEdged([row(0.6), informationalRow])).toEqual([row(0.6)]);
  });

  it("is a stable sort for exactly-tied scores", () => {
    const a = { ...row(0.6), player: "A" };
    const b = { ...row(0.6), player: "B" };
    expect(rankEdged([a, b]).map((r) => r.player)).toEqual(["A", "B"]);
  });
});

describe("anchor tiers", () => {
  it("applies the tier's own highlight floor", () => {
    expect(isHighlighted({ market_edge: 0.035 })).toBe(true);                       // sharp floor .03
    expect(isHighlighted({ market_edge: 0.035, anchor_tier: "anchor_app" })).toBe(false); // .04
    expect(isHighlighted({ market_edge: 0.045, anchor_tier: "anchor_app" })).toBe(true);
    expect(isHighlighted({ market_edge: 0.045, anchor_tier: "soft" })).toBe(false); // .05
    expect(isHighlighted({ market_edge: 0.055, anchor_tier: "soft" })).toBe(true);
  });
  it("labels tiers for the badge", () => {
    expect(tierLabel({})).toBe(null);
    expect(tierLabel({ anchor_tier: "anchor_app" })).toBe("APP");
    expect(tierLabel({ anchor_tier: "soft" })).toBe("SOFT");
  });
});
