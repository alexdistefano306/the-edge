import { describe, it, expect } from "vitest";
import { deriveHealth } from "@/lib/health";

const NOW = "2026-07-08T22:00:00Z";
const base = { now: NOW, boardAt: null, evAt: null, clvAt: null, gradedAt: null, settledAt: null };

describe("deriveHealth", () => {
  it("fresh board is ok, overnight-gap board is late, day-old is stale", () => {
    expect(deriveHealth({ ...base, boardAt: "2026-07-08T21:30:00Z" }).scan).toBe("ok");
    expect(deriveHealth({ ...base, boardAt: "2026-07-08T10:00:00Z" }).scan).toBe("late");
    expect(deriveHealth({ ...base, boardAt: "2026-07-07T10:00:00Z" }).scan).toBe("stale");
  });
  it("nightly robots tolerate two nights before stale", () => {
    expect(deriveHealth({ ...base, clvAt: "2026-07-07T08:00:00Z" }).clv).toBe("ok");     // ~38h
    expect(deriveHealth({ ...base, clvAt: "2026-07-05T08:00:00Z" }).clv).toBe("late");   // ~86h
    expect(deriveHealth({ ...base, clvAt: "2026-07-01T08:00:00Z" }).clv).toBe("stale");
  });
  it("missing or unparseable data is unknown, never red", () => {
    const h = deriveHealth(base);
    expect(h.scan).toBe("unknown");
    expect(h.grade).toBe("unknown");
    expect(deriveHealth({ ...base, evAt: "not-a-date" }).ev).toBe("unknown");
  });
  it("date-only timestamps (grade/settle anchors) parse fine", () => {
    expect(deriveHealth({ ...base, gradedAt: "2026-07-08" }).grade).toBe("ok");
  });
});
