import { describe, it, expect } from "vitest";
import { MODULES, visibleModules, type AdminModuleDef } from "../moduleRegistry";

const noLoad = () => Promise.resolve({ default: () => null });
const defs: AdminModuleDef[] = [
  { id: "a", labelEn: "A", labelAr: "أ", permission: "users.view", load: noLoad },
  { id: "b", labelEn: "B", labelAr: "ب", permission: "system.flags", flag: "rashid", load: noLoad },
  { id: "c", labelEn: "C", labelAr: "ج", permission: "roles.view", load: noLoad },
];

describe("module registry", () => {
  it("shows a module only with permission, switch on and healthy backend", () => {
    const me = { permissions: ["users.view", "system.flags"], flags: { rashid: true } };
    const r = visibleModules(defs, me, { a: "ok" });
    expect(r.visible.map((m) => m.id)).toEqual(["a", "b"]);
    expect(r.hidden).toEqual([{ id: "c", reason: "no_permission" }]);
  });

  it("hides a module whose switch is off", () => {
    const me = { permissions: ["system.flags"], flags: { rashid: false } };
    expect(visibleModules(defs, me).hidden).toContainEqual({ id: "b", reason: "flag_off" });
  });

  it("hides a module whose backend probe failed, keeps one still unknown", () => {
    const me = { permissions: ["users.view", "system.flags"], flags: { rashid: true } };
    const r = visibleModules(defs, me, { a: "down", b: "unknown" });
    expect(r.hidden).toContainEqual({ id: "a", reason: "unhealthy" });
    expect(r.visible.map((m) => m.id)).toEqual(["b"]);
  });

  it("keeps a default-off module hidden until its switch row exists and is on", () => {
    const d: AdminModuleDef[] = [{ id: "s", labelEn: "S", labelAr: "س", permission: "sources.view", flag: "scraper_control_center", flagOffByDefault: true, load: noLoad }];
    const perms = ["sources.view"];
    expect(visibleModules(d, { permissions: perms, flags: {} }).hidden).toContainEqual({ id: "s", reason: "flag_off" });
    expect(visibleModules(d, { permissions: perms, flags: { scraper_control_center: false } }).visible).toEqual([]);
    expect(visibleModules(d, { permissions: perms, flags: { scraper_control_center: true } }).visible.map((m) => m.id)).toEqual(["s"]);
  });

  it("shows nothing before the user is known", () => {
    expect(visibleModules(defs, null).visible).toEqual([]);
  });

  it("every real module names a catalogue permission and a health path", () => {
    for (const m of MODULES) {
      expect(m.permission).toMatch(/^[a-z_]+\.[a-z_]+$/);
      expect(m.healthPath).toMatch(/^\/(admin-api|rashid\/admin|payments\/admin)\//);
    }
  });
});
