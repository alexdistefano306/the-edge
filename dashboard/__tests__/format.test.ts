import { describe, it, expect } from "vitest";
import { leanColor, fmtProb, fmtPct, signedEdge, fmtSigned, skipReasonLabel, fmtEdgePts, fmtAmerican, fmtMoney, fmtSignedMoney, fmtRoi } from "@/lib/format";

describe("format", () => {
  it("leanColor maps direction to one calm accent", () => {
    expect(leanColor("OVER")).toContain("over");
    expect(leanColor("UNDER")).toContain("under");
    expect(leanColor("lean")).toContain("faint");
  });
  it("fmtProb renders a leading-dot 2dp prob, dash for null", () => {
    expect(fmtProb(0.88)).toBe(".88");
    expect(fmtProb(0.5)).toBe(".50");
    expect(fmtProb(null)).toBe("—");
  });
  it("fmtPct renders a rounded percent, dash for null", () => {
    expect(fmtPct(0.667)).toBe("67%");
    expect(fmtPct(null)).toBe("—");
  });
  it("signedEdge maps prob to a coin-flip-relative edge", () => {
    expect(signedEdge(0.88)).toBe(76);
    expect(signedEdge(0.08)).toBe(-84);
    expect(signedEdge(0.5)).toBe(0);
    expect(signedEdge(null)).toBe(null);
  });
  it("fmtSigned prefixes positives with +", () => {
    expect(fmtSigned(76)).toBe("+76%");
    expect(fmtSigned(-84)).toBe("-84%");
    expect(fmtSigned(null)).toBe("—");
  });
  it("skipReasonLabel humanizes known codes and passes through unknown", () => {
    expect(skipReasonLabel("player_id_unresolved")).toBe("No MLB StatsAPI match");
    expect(skipReasonLabel(null)).toBe("");
    expect(skipReasonLabel("weird")).toBe("weird");
  });
  it("fmtEdgePts renders signed edge in points, dash for null", () => {
    expect(fmtEdgePts(0.0855)).toBe("+8.6");
    expect(fmtEdgePts(-0.031)).toBe("-3.1");
    expect(fmtEdgePts(0)).toBe("+0.0");
    expect(fmtEdgePts(null)).toBe("—");
  });
  it("fmtAmerican signs odds, dash for null", () => {
    expect(fmtAmerican(-157)).toBe("-157");
    expect(fmtAmerican(115)).toBe("+115");
    expect(fmtAmerican(null)).toBe("—");
  });
  it("fmtMoney renders USD, dash for null", () => {
    expect(fmtMoney(130)).toBe("$130.00");
    expect(fmtMoney(-20)).toBe("-$20.00");
    expect(fmtMoney(null)).toBe("—");
  });
  it("fmtSignedMoney prefixes positive P/L with +", () => {
    expect(fmtSignedMoney(35)).toBe("+$35.00");
    expect(fmtSignedMoney(-20)).toBe("-$20.00");
    expect(fmtSignedMoney(0)).toBe("+$0.00");
  });
  it("fmtRoi renders a signed percent, dash for null", () => {
    expect(fmtRoi(0.5833)).toBe("+58.3%");
    expect(fmtRoi(-0.1)).toBe("-10.0%");
    expect(fmtRoi(null)).toBe("—");
  });
});
