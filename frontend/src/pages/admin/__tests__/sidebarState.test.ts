import { describe, expect, it } from "vitest";
import { initialSidebarCollapsed } from "../sidebarState";

describe("initialSidebarCollapsed", () => {
  it("collapses on a phone-width viewport even when the saved value is expanded", () => {
    expect(initialSidebarCollapsed("0", 375)).toBe(true);
    expect(initialSidebarCollapsed(null, 375)).toBe(true);
  });

  it("keeps the saved choice on a desktop viewport", () => {
    expect(initialSidebarCollapsed(null, 1440)).toBe(false);
    expect(initialSidebarCollapsed("0", 1440)).toBe(false);
    expect(initialSidebarCollapsed("1", 1440)).toBe(true);
  });
});
