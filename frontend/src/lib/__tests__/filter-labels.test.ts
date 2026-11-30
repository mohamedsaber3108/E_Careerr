import { describe, expect, it } from "vitest";

import { filterLabel } from "@/lib/filter-labels";

describe("filterLabel (jobs page chips)", () => {
  it("shows the menu word in English, not the URL value", () => {
    expect(filterLabel("locationType", "onsite", false)).toBe("On-site");
    expect(filterLabel("employmentType", "internship", false)).toBe("Internship");
    expect(filterLabel("experienceLevel", "entry", false)).toBe("Entry Level");
  });

  it("shows Arabic on Arabic pages", () => {
    expect(filterLabel("employmentType", "internship", true)).toBe("تدريب");
    expect(filterLabel("industry", "technology", true)).toBe("التكنولوجيا");
  });

  it("treats prototype names as unknown values", () => {
    expect(filterLabel("industry", "constructor", false)).toBe("constructor");
    expect(filterLabel("industry", "__proto__", true)).toBe("__proto__");
    expect(filterLabel("constructor", "x", false)).toBe("x");
    expect(filterLabel("industry", "toString", false)).toBe("toString");
  });

  it("keeps an unknown value as it is", () => {
    expect(filterLabel("industry", "space", false)).toBe("space");
    expect(filterLabel("other", "x", true)).toBe("x");
  });
});
