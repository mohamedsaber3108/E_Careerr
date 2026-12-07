import { describe, it, expect } from "vitest";
import { MODULES, visibleModules } from "../moduleRegistry";
import { LEGACY_TAB_MODULES } from "../legacyTabModules";

/** Moved AdminDashboard tabs and the permission each one needs (apps/core/rbac.py). */
const EXPECTED: Record<string, string> = {
  "analytics-legacy": "reports.view",
  "csv-import": "jobs.import",
  "media": "content.review",
  "overview": "reports.view",
  "jobs": "jobs.moderate",
  "sources-legacy": "sources.manage",
  "audit": "audit.view",
  "talent": "employers.verify",
  "rashid-usage": "reports.view",
  "notification-center": "reports.view",
  "settings-hub": "system.flags",
  "companies-legacy": "employers.verify",
  "packages-legacy": "pricing.manage",
  "verification": "jobs.moderate",
  "matching": "reports.view",
  "interviews": "reports.view",
  "ai-center": "reports.view",
  "system-health-legacy": "system.health",
  "scraping": "sources.manage",
  "automations": "sources.manage",
  "security": "users.view",
  "search-admin": "users.view",
  "copilot": "admin.copilot",
};

describe("legacy tab modules", () => {
  it("are registered in the console with the expected permission", () => {
    for (const [id, perm] of Object.entries(EXPECTED)) {
      const m = MODULES.find((x) => x.id === id);
      expect(m, id).toBeDefined();
      expect(m!.permission).toBe(perm);
    }
    expect(LEGACY_TAB_MODULES.map((m) => m.id).sort()).toEqual(Object.keys(EXPECTED).sort());
  });

  it("shows each module only to staff who hold its permission", () => {
    for (const [id, perm] of Object.entries(EXPECTED)) {
      const withIt = visibleModules(MODULES, { permissions: [perm], flags: {} }).visible.map((m) => m.id);
      const without = visibleModules(MODULES, { permissions: [], flags: {} }).visible.map((m) => m.id);
      expect(withIt).toContain(id);
      expect(without).not.toContain(id);
    }
  });

  it("loads every module component", async () => {
    for (const m of LEGACY_TAB_MODULES) {
      const mod = await m.load();
      expect(typeof mod.default, m.id).toBe("function");
    }
  });
});
