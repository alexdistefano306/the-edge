import { describe, it, expect } from "vitest";
import {
  BOOK_META, UNKNOWN_BOOK, bookMeta, booksInBoard, discLeagues, primaryOutlier,
  directionPill, fmtLine, clusterPoints, isOutlierCell, pillToneClass,
} from "@/lib/discrepancy";
import type { LineDiscrepancy, Outlier } from "@/lib/discrepancy";
import { chipInk } from "@/components/BookLogo";

const entry = (overrides: Partial<LineDiscrepancy> = {}): LineDiscrepancy => ({
  league: "mlb",
  player: "A. Player",
  prop_type: "Hits",
  lines: { pinnacle: 16.5, fanduel: 16.5, dk: 16.5, underdog: 16.5, prizepicks: 18.5 },
  consensus: 16.5,
  agree: 4,
  book_count: 5,
  outliers: [
    { book: "prizepicks", line: 18.5, delta: 2, kind: "bet", side: "under" },
  ],
  top_delta: 2,
  rel_delta: 2 / 16.5,
  ...overrides,
});

describe("booksInBoard", () => {
  it("returns only present books, in BOOK_ORDER order", () => {
    const e = entry({ lines: { dk: 16.5, pinnacle: 16.5, underdog: 18.5 } });
    expect(booksInBoard([e])).toEqual(["pinnacle", "dk", "underdog"]);
  });

  it("appends a data-only unknown book at the end", () => {
    const e = entry({ lines: { pinnacle: 16.5, dk: 16.5, newbook: 18.5 } });
    expect(booksInBoard([e])).toEqual(["pinnacle", "dk", "newbook"]);
  });
});

describe("discLeagues", () => {
  it("orders mlb before wnba before an unknown league, and dedupes", () => {
    const entries = [
      entry({ league: "xyz" }),
      entry({ league: "wnba" }),
      entry({ league: "mlb" }),
      entry({ league: "mlb" }),
    ];
    expect(discLeagues(entries)).toEqual(["mlb", "wnba", "xyz"]);
  });
});

describe("bookMeta", () => {
  it("returns UNKNOWN_BOOK for an unseen key", () => {
    expect(bookMeta("someNewBook")).toEqual(UNKNOWN_BOOK);
  });
  it("returns the mapped meta for a known key", () => {
    expect(bookMeta("fanduel")).toEqual(BOOK_META.fanduel);
  });
});

describe("primaryOutlier", () => {
  it("prefers a bet outlier over an earlier sharp_move outlier", () => {
    const sharp: Outlier = { book: "pinnacle", line: 14.5, delta: 2, kind: "sharp_move", side: null };
    const bet: Outlier = { book: "prizepicks", line: 18.5, delta: 1.5, kind: "bet", side: "under" };
    const e = entry({ outliers: [sharp, bet], top_delta: 2 });
    expect(primaryOutlier(e)).toEqual(bet);
  });

  it("returns null on an empty outliers list", () => {
    expect(primaryOutlier(entry({ outliers: [] }))).toBeNull();
  });

  it("falls back to outliers[0] when there is no bet outlier", () => {
    const sharp: Outlier = { book: "pinnacle", line: 14.5, delta: 2, kind: "sharp_move", side: null };
    expect(primaryOutlier(entry({ outliers: [sharp] }))).toEqual(sharp);
  });
});

describe("directionPill", () => {
  it("renders an under pill with the book display name and formatted line", () => {
    const e = entry({
      outliers: [{ book: "prizepicks", line: 18.5, delta: 2, kind: "bet", side: "under" }],
    });
    expect(directionPill(e)).toEqual({ text: "UNDER 18.5 @ PrizePicks", tone: "under" });
  });

  it("renders an over pill", () => {
    const e = entry({
      outliers: [{ book: "underdog", line: 2.0, delta: 1, kind: "bet", side: "over" }],
    });
    expect(directionPill(e)).toEqual({ text: "OVER 2 @ Underdog", tone: "over" });
  });

  it("renders a sharp move pill", () => {
    const e = entry({
      outliers: [{ book: "pinnacle", line: 14.5, delta: 2, kind: "sharp_move", side: null }],
    });
    expect(directionPill(e)).toEqual({ text: "SHARP MOVE", tone: "sharp" });
  });

  it("returns null when there are no outliers", () => {
    expect(directionPill(entry({ outliers: [] }))).toBeNull();
  });
});

describe("clusterPoints", () => {
  it("5-at-16.5 + 1-at-18.5 -> two points, consensus/outlier roles, x 0.0 and 1.0", () => {
    const e = entry({
      lines: { pinnacle: 16.5, fanduel: 16.5, dk: 16.5, underdog: 16.5, parlayplay: 16.5, prizepicks: 18.5 },
      consensus: 16.5,
    });
    expect(clusterPoints(e)).toEqual([
      { value: 16.5, x: 0.0, role: "consensus", count: 5 },
      { value: 18.5, x: 1.0, role: "outlier", count: 1 },
    ]);
  });

  it("all-equal lines collapse to a single point at x 0.5", () => {
    const e = entry({
      lines: { pinnacle: 21, fanduel: 21, dk: 21 },
      consensus: 21,
    });
    expect(clusterPoints(e)).toEqual([{ value: 21, x: 0.5, role: "consensus", count: 3 }]);
  });

  it("a value <0.5 off consensus gets role 'other'", () => {
    const e = entry({
      lines: { pinnacle: 16.5, fanduel: 16.5, dk: 16.8, prizepicks: 18.5 },
      consensus: 16.5,
    });
    const points = clusterPoints(e);
    const other = points.find((p) => p.value === 16.8);
    expect(other).toEqual({ value: 16.8, x: (16.8 - 16.5) / (18.5 - 16.5), role: "other", count: 1 });
  });
});

describe("isOutlierCell", () => {
  it("is true for a book that appears in outliers", () => {
    expect(isOutlierCell(entry(), "prizepicks")).toBe(true);
  });

  it("is false for a book that agrees with consensus (not an outlier)", () => {
    expect(isOutlierCell(entry(), "fanduel")).toBe(false);
  });

  it("is false for a book absent from the entry entirely", () => {
    expect(isOutlierCell(entry(), "onyxodds")).toBe(false);
  });

  it("is false when there are no outliers", () => {
    expect(isOutlierCell(entry({ outliers: [] }), "prizepicks")).toBe(false);
  });
});

describe("pillToneClass", () => {
  it("maps under -> emerald (green)", () => {
    expect(pillToneClass("under")).toBe("border-emerald-500/40 bg-emerald-500/15 text-emerald-300");
  });

  it("maps over -> rose (red)", () => {
    expect(pillToneClass("over")).toBe("border-rose-500/40 bg-rose-500/15 text-rose-300");
  });

  it("maps sharp -> amber", () => {
    expect(pillToneClass("sharp")).toBe("border-amber-500/40 bg-amber-500/15 text-amber-300");
  });
});

describe("chipInk", () => {
  it("returns white ink for a dark background (Pinnacle red)", () => {
    expect(chipInk(BOOK_META.pinnacle.color)).toBe("#ffffff");
  });

  it("returns dark ink for a light background (DraftKings green)", () => {
    expect(chipInk(BOOK_META.dk.color)).toBe("#0e0f12");
  });
});

describe("fmtLine", () => {
  it("16.5 -> '16.5'", () => {
    expect(fmtLine(16.5)).toBe("16.5");
  });
  it("2.0 -> '2'", () => {
    expect(fmtLine(2.0)).toBe("2");
  });
  it("21 -> '21'", () => {
    expect(fmtLine(21)).toBe("21");
  });
});
