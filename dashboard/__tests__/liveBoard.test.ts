import { describe, it, expect } from "vitest";
import { isFresh } from "@/lib/liveBoard";

describe("live board freshness", () => {
  it("fresh within 60s, stale after", () => {
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:00:45Z")).toBe(true);
    expect(isFresh("2026-07-08T22:00:00Z", "2026-07-08T22:01:30Z")).toBe(false);
    expect(isFresh("junk", "2026-07-08T22:00:00Z")).toBe(false);
  });
});
