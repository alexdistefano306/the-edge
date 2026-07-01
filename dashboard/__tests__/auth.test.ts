import { describe, it, expect } from "vitest";
import { checkBasicAuth } from "@/lib/auth";

const basic = (u: string, p: string) => "Basic " + Buffer.from(`${u}:${p}`).toString("base64");

describe("checkBasicAuth", () => {
  it("accepts the exact user:pass", () => {
    expect(checkBasicAuth(basic("alex", "hunter2"), "alex", "hunter2")).toBe(true);
  });
  it("rejects wrong password, wrong scheme, junk, and missing header", () => {
    expect(checkBasicAuth(basic("alex", "wrong"), "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth("Bearer abc", "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth("Basic not-base64!!!", "alex", "hunter2")).toBe(false);
    expect(checkBasicAuth(null, "alex", "hunter2")).toBe(false);
  });
  it("handles a password containing a colon", () => {
    expect(checkBasicAuth(basic("alex", "a:b:c"), "alex", "a:b:c")).toBe(true);
  });
});
