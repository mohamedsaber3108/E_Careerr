import { describe, it, expect } from "vitest";
import { honestCount, UNKNOWN } from "@/lib/landing-stats";

describe("honestCount (one stats source for the landing page)", () => {
  it("rounds real counts down, never up", () => {
    expect(honestCount(12400)).toEqual({ value: 10000, text: "10K", suffix: "+" });
    expect(honestCount(9876)).toEqual({ value: 9000, text: "9K", suffix: "+" });
    expect(honestCount(1240)).toEqual({ value: 1000, text: "1K", suffix: "+" });
    expect(honestCount(260)).toEqual({ value: 250, text: "250", suffix: "+" });
    expect(honestCount(42)).toEqual({ value: 42, text: "42", suffix: "+" });
  });

  it("shows small counts as they are, with no plus", () => {
    expect(honestCount(7)).toEqual({ value: 7, text: "7", suffix: "" });
    expect(honestCount(0)).toEqual({ value: 0, text: "0", suffix: "" });
  });

  it("has no number for an unknown count", () => {
    expect(honestCount(undefined)).toBeNull();
    expect(honestCount(null)).toBeNull();
    expect(honestCount(Number.NaN)).toBeNull();
    expect(honestCount(-1)).toBeNull();
    expect(UNKNOWN).toBe("—");
  });
});
