import { describe, it, expect } from "vitest";
import { formatNumber, formatDate, formatCurrency, formatPercent, isArabic, localeFor, formatTime } from "../format";

describe("lib/format", () => {
  it("picks the locale from a boolean or a language code", () => {
    expect(localeFor(true)).toBe("ar-EG");
    expect(localeFor("ar")).toBe("ar-EG");
    expect(localeFor("ar-SA")).toBe("ar-EG");
    expect(localeFor(false)).toBe("en-US");
    expect(localeFor("en")).toBe("en-US");
    expect(isArabic("EN")).toBe(false);
  });

  it("formats numbers with the locale's digits and separators", () => {
    expect(formatNumber(12345.5, "en")).toBe("12,345.5");
    expect(formatNumber(12345, "ar")).toMatch(/[\u0660-\u0669]/);
    expect(formatNumber(null, "en")).toBe("—");
    expect(formatNumber("abc", "en")).toBe("abc");
  });

  it("formats percent and currency through Intl", () => {
    expect(formatPercent(0.25, "en")).toBe("25%");
    expect(formatCurrency(1500, "EGP", "en")).toContain("1,500");
    expect(formatCurrency(1500, "EGP", "ar")).toMatch(/[\u0660-\u0669]/);
    expect(formatCurrency(10, "NOT_A_CODE", "en")).toContain("NOT_A_CODE");
  });

  it("formats dates and times, and tolerates bad input", () => {
    const d = new Date(Date.UTC(2026, 11, 6, 15, 30));
    expect(formatDate(d, "en", { year: "numeric", month: "short", day: "numeric", timeZone: "UTC" })).toBe("Dec 6, 2026");
    expect(formatDate(d, "ar", { year: "numeric", month: "long", timeZone: "UTC" })).toMatch(/[\u0600-\u06FF]/);
    expect(formatDate("not a date", "en")).toBe("—");
    expect(formatTime(undefined, "en")).toBe("—");
  });
});
