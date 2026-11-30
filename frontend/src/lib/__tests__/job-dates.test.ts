import { describe, expect, it } from "vitest";

import { deadlineLabel } from "@/lib/job-dates";

const before = new Date("2026-12-01T12:00:00Z");
const after = new Date("2026-12-20T12:00:00Z");

describe("deadlineLabel (O19-8.4)", () => {
  it("says apply by the date, in English", () => {
    expect(deadlineLabel("2026-12-15", false, before)).toBe("Apply by 15 Dec 2026");
  });

  it("says it in Arabic on Arabic pages", () => {
    expect(deadlineLabel("2026-12-15", true, before)).toMatch(/^قدّم قبل /);
  });

  it("says closed after the deadline day", () => {
    expect(deadlineLabel("2026-12-15", false, after)).toBe("Closed on 15 Dec 2026");
    expect(deadlineLabel("2026-12-15", true, after)).toMatch(/^أُغلق التقديم في /);
  });

  it("is still open during the deadline day itself", () => {
    expect(deadlineLabel("2026-12-15", false, new Date("2026-12-15T23:00:00Z"))).toBe("Apply by 15 Dec 2026");
  });

  it("gives nothing for a missing or bad date", () => {
    expect(deadlineLabel(undefined, false)).toBeNull();
    expect(deadlineLabel("", false)).toBeNull();
    expect(deadlineLabel("not-a-date", false)).toBeNull();
  });
});
