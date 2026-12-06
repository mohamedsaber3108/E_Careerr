import { describe, expect, it } from "vitest";
import { MODULES, visibleModules } from "../moduleRegistry";

describe("CMS console module", () => {
  const cms = MODULES.filter((m) => m.id === "cms");

  it("is registered once, behind content.review and the cms_console switch", () => {
    expect(cms).toHaveLength(1);
    expect(cms[0].permission).toBe("content.review");
    expect(cms[0].flag).toBe("cms_console");
    expect(cms[0].flagOffByDefault).toBe(true);
  });

  it("is hidden while the switch is off or missing, and shown when on", () => {
    const perms = ["content.review"];
    expect(visibleModules(cms, { permissions: perms, flags: {} }).hidden[0].reason).toBe("flag_off");
    expect(visibleModules(cms, { permissions: perms, flags: { cms_console: false } }).visible).toHaveLength(0);
    expect(visibleModules(cms, { permissions: perms, flags: { cms_console: true } }).visible).toHaveLength(1);
    expect(visibleModules(cms, { permissions: [], flags: { cms_console: true } }).hidden[0].reason).toBe("no_permission");
  });
});
