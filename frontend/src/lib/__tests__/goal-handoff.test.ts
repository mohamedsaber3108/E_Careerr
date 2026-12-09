import { describe, it, expect, beforeEach } from "vitest";
import {
  parseGoal,
  readGoalParam,
  goalPath,
  storeGoal,
  readStoredGoal,
  clearGoal,
  GOAL_PATHS,
} from "../goal-handoff";

describe("goal-handoff allowlist", () => {
  beforeEach(() => sessionStorage.clear());

  it("accepts every known goal and maps it to a fixed internal path", () => {
    for (const g of Object.keys(GOAL_PATHS)) {
      const goal = parseGoal(g);
      expect(goal).toBe(g);
      expect(goalPath(goal!)).toMatch(/^\/app\/[a-z-]+$/);
    }
  });

  it.each([
    "https://evil.example",
    "//evil.example",
    "/app/jobs",
    "search ",
    "SEARCH",
    "<script>alert(1)</script>",
    "__proto__",
    "constructor",
    "toString",
    "",
  ])("ignores unknown or malicious goal %j", (value) => {
    expect(parseGoal(value)).toBeNull();
    expect(readGoalParam(`?goal=${encodeURIComponent(value)}`)).toBeNull();
  });

  it("ignores a missing goal", () => {
    expect(parseGoal(null)).toBeNull();
    expect(parseGoal(undefined)).toBeNull();
    expect(readGoalParam("")).toBeNull();
  });

  it("reads the goal from a query string", () => {
    expect(readGoalParam("?next=/app/jobs&goal=cv")).toBe("cv");
  });

  it("keeps a stored goal until cleared and drops a tampered stored value", () => {
    storeGoal("alerts");
    expect(readStoredGoal()).toBe("alerts");
    clearGoal();
    expect(readStoredGoal()).toBeNull();
    sessionStorage.setItem("usam_goal", "https://evil.example");
    expect(readStoredGoal()).toBeNull();
  });
});
