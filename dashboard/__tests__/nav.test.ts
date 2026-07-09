import { describe, it, expect } from "vitest";
import { parseHash, toHash, DEFAULT_NAV } from "@/lib/nav";

describe("nav hash codec", () => {
  it("round-trips every state", () => {
    for (const nav of [
      { feed: "reasoning", sub: "focus" }, { feed: "reasoning", sub: "board" },
      { feed: "reasoning", sub: "builder" }, { feed: "market", sub: "focus" },
      { feed: "live", sub: "focus" }, { feed: "ledger", sub: "focus" }, { feed: "eval", sub: "focus" },
    ] as const) {
      expect(parseHash(toHash(nav))).toEqual(nav);
    }
  });
  it("hash strings are stable and linkable", () => {
    expect(toHash({ feed: "reasoning", sub: "board" })).toBe("#reasoning/board");
    expect(toHash({ feed: "market", sub: "focus" })).toBe("#market");
  });
  it("junk and empty hashes fall back to the default", () => {
    expect(parseHash("")).toEqual(DEFAULT_NAV);
    expect(parseHash("#nonsense/whatever")).toEqual(DEFAULT_NAV);
    expect(parseHash("#reasoning/junk")).toEqual({ feed: "reasoning", sub: "focus" });
  });
});
