import { describe, expect, it } from "vitest";
import { formatMinor } from "@/lib/format";

describe("formatMinor", () => {
  it("uses the decimals of each currency", () => {
    expect(formatMinor(9900, "EGP", "en-EG")).toContain("99.00");
    expect(formatMinor(469, "JPY", "en-US")).toBe("¥469");
    expect(formatMinor(1500, "KWD", "en-US")).toContain("1.500");
  });
});
