import { describe, it, expect, afterEach } from "vitest";
import { hasInAppHistory, parentRoute } from "@/lib/back-navigation";

describe("hasInAppHistory", () => {
  afterEach(() => {
    window.history.replaceState(null, "");
  });

  it("is false for the first entry of the session (key 'default')", () => {
    window.history.replaceState({ idx: 3 }, "");
    expect(hasInAppHistory("default")).toBe(false);
  });

  it("is false at idx 0 (deep link, then a redirect)", () => {
    window.history.replaceState({ idx: 0 }, "");
    expect(hasInAppHistory("k1")).toBe(false);
  });

  it("is true at idx > 0", () => {
    window.history.replaceState({ idx: 2 }, "");
    expect(hasInAppHistory("k1")).toBe(true);
  });

  it("is true when no idx is stored (memory router)", () => {
    window.history.replaceState(null, "");
    expect(hasInAppHistory("k1")).toBe(true);
  });
});

describe("parentRoute", () => {
  it("maps detail pages to their list and unknown pages to home", () => {
    expect(parentRoute("/app/jobs/123")).toBe("/app/jobs");
    expect(parentRoute("/companies/acme")).toBe("/app/companies");
    expect(parentRoute("/app/employer/jobs/new")).toBe("/app/employer/dashboard");
    expect(parentRoute("/app/settings")).toBe("/app/dashboard");
    expect(parentRoute("/about")).toBe("/");
  });
});
