import { describe, it, expect } from "vitest";
import { etDateString } from "@/lib/dates";

describe("etDateString", () => {
  it("returns the America/New_York calendar date as YYYY-MM-DD", () => {
    // 1:30am UTC = 9:30pm ET the previous day (EDT, UTC-4) — the bug case: UTC says the 30th, ET is still the 29th.
    expect(etDateString(new Date("2026-06-30T01:30:00Z"))).toBe("2026-06-29");
    // noon UTC = 8am ET, same day
    expect(etDateString(new Date("2026-06-29T16:00:00Z"))).toBe("2026-06-29");
  });
});
