/**
 * Browser extension security checks (browser-extension/SECURITY_REVIEW.md). Static checks on the manifest and the
 * scripts, plus the service worker's sender rules run against a fake chrome API.
 */
import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it, vi } from "vitest";

const extDir = path.resolve(__dirname, "../../../../browser-extension");
const read = (f: string) => readFileSync(path.join(extDir, f), "utf8");
const manifest = JSON.parse(read("manifest.json"));
const scripts = readdirSync(extDir).filter((f) => f.endsWith(".js"));
const contentScripts = scripts.filter((f) => f.startsWith("content-") || f.startsWith("ats-"));

describe("manifest", () => {
  it("is MV3 with only the storage permission, no tabs, history, cookies or all-urls", () => {
    expect(manifest.manifest_version).toBe(3);
    expect(manifest.permissions).toEqual(["storage"]);
    expect(manifest.optional_permissions).toBeUndefined();
    const everything = JSON.stringify(manifest);
    for (const bad of ["<all_urls>", "\"tabs\"", "\"history\"", "\"cookies\"", "\"webRequest\"", "\"scripting\"",
      "\"nativeMessaging\"", "\"declarativeNetRequest\"", "http://", "*://", "https://*/*"]) {
      expect(everything).not.toContain(bad);
    }
  });

  it("host permissions are the E-Career API origin only", () => {
    expect(manifest.host_permissions).toEqual(["https://jobs.usamif.com/*"]);
  });

  it("every content script match is https and named to one ATS host or the E-Career site", () => {
    const allowed = ["boards.greenhouse.io", "job-boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com",
      "apply.workable.com", "jobs.smartrecruiters.com", ".teamtailor.com", ".recruitee.com", ".myworkdayjobs.com",
      ".icims.com", "jobs.usamif.com"];
    for (const cs of manifest.content_scripts) {
      for (const m of cs.matches as string[]) {
        expect(m.startsWith("https://")).toBe(true);
        const host = m.slice("https://".length).split("/")[0];
        expect(allowed.some((a) => (a.startsWith(".") ? host === `*${a}` : host === a))).toBe(true);
      }
    }
  });

  it("form-filling scripts run only on application form pages, never on a whole ATS site", () => {
    const fill = manifest.content_scripts.filter((c: { js: string[] }) =>
      c.js.some((j: string) => /^content-(ats|greenhouse|lever|ashby)\.js$/.test(j)));
    expect(fill.length).toBe(9);
    for (const cs of fill) {
      for (const m of cs.matches as string[]) {
        const pathPart = m.slice("https://".length).split("/").slice(1).join("/");
        expect(pathPart.length).toBeGreaterThan(1); // more than a bare "*"
        expect(pathPart).not.toBe("*");
      }
    }
  });

  it("has an extension-pages CSP without unsafe-eval or unsafe-inline, and a service worker", () => {
    const csp: string = manifest.content_security_policy.extension_pages;
    expect(csp).toMatch(/script-src 'self'/);
    expect(csp).not.toMatch(/unsafe-eval|unsafe-inline|wasm-unsafe-eval|https?:\/\/[^ ;]*(?<!usamif\.com)[ ;]/);
    expect(csp).toMatch(/object-src 'self'/);
    expect(manifest.background.service_worker).toBe("background.js");
    expect(manifest.web_accessible_resources).toBeUndefined();
    expect(manifest.externally_connectable).toBeUndefined();
  });
});

describe("scripts", () => {
  it.each(scripts)("%s: no eval, Function constructor, remote code or HTML injection", (f) => {
    const src = read(f).replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    expect(src).not.toMatch(/\beval\s*\(|new Function\s*\(|\bFunction\s*\(|setTimeout\s*\(\s*["'`]|setInterval\s*\(\s*["'`]/);
    expect(src).not.toMatch(/innerHTML|outerHTML|insertAdjacentHTML|document\.write|createContextualFragment/);
    expect(src).not.toMatch(/importScripts\s*\(\s*["']https?:|import\s*\(\s*["']https?:|<script|script\.src/);
    expect(src).not.toMatch(/localStorage|document\.cookie/);
  });

  it("popup.html loads only its own script and has no inline script or handler", () => {
    const html = read("popup.html");
    expect(html.match(/<script[^>]*>/g)).toEqual(['<script src="popup.js">']);
    expect(html).not.toMatch(/\son[a-z]+=|javascript:|https?:\/\/[^"' ]+\.js/i);
  });

  it("only background.js and the popup read the token or call the API", () => {
    for (const f of scripts) {
      const src = read(f);
      const touches = /eck_token|ExtToken|api\/v1/.test(src);
      expect(touches).toBe(f === "background.js" || f === "popup.js");
    }
  });

  it("the token is kept in chrome.storage.local, and the API origin is the only fetch target", () => {
    for (const f of ["background.js", "popup.js"]) {
      const src = read(f);
      expect(src).toContain("chrome.storage.local");
      for (const url of src.match(/https?:\/\/[^"'`\s)]+/g) ?? []) expect(url).toBe("https://jobs.usamif.com/api/v1");
    }
    expect(read("background.js")).toMatch(/credentials: "omit"/);
  });

  it("content scripts only message the worker with fixed message types", () => {
    for (const f of contentScripts) {
      const src = read(f);
      for (const m of src.matchAll(/sendMessage\(\s*\{\s*type:\s*"([^"]+)"/g)) {
        expect(["ecareer:profile", "ecareer:confirm"]).toContain(m[1]);
      }
      expect(src).not.toMatch(/window\.addEventListener\(\s*["']message|postMessage|onMessageExternal/);
    }
    expect(read("content-site.js")).not.toMatch(/sendMessage|storage|postMessage/);
  });
});

// ── the service worker's message rules, run against a fake chrome API ─────────
async function loadWorker() {
  const store: Record<string, unknown> = { eck_token: "eck_secret" };
  let listener: (m: unknown, s: unknown, r: (x: unknown) => void) => boolean = () => false;
  const fetchMock = vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ data: { email: "a@b.c" } }) }));
  const g = globalThis as Record<string, unknown>;
  const atsConfirm = (await import("node:module")).createRequire(import.meta.url)(path.join(extDir, "ats-confirm.js"));
  g.importScripts = () => { g.EcareerAtsConfirm = atsConfirm; };
  g.chrome = {
    runtime: { id: "ext-id", onMessage: { addListener: (fn: typeof listener) => { listener = fn; } } },
    storage: { local: { get: async (k: string) => ({ [k]: store[k] }), remove: async (k: string) => { delete store[k]; } } },
  };
  g.fetch = fetchMock;
  new Function(read("background.js"))();
  return { store, fetchMock, send: (m: unknown, s: unknown) => new Promise<unknown>((resolve) => {
    const async = listener(m, s, resolve);
    if (!async) resolve("ignored");
  }) };
}
const tabSender = (url: string, id = "ext-id") => ({ id, tab: { id: 1 }, url });

describe("service worker sender checks", () => {
  it("answers a profile request from this extension on an ATS page, with the token only in the header", async () => {
    const w = await loadWorker();
    const res = (await w.send({ type: "ecareer:profile" }, tabSender("https://boards.greenhouse.io/acme/jobs/1"))) as any;
    expect(res.ok).toBe(true);
    const [url, init] = w.fetchMock.mock.calls[0] as unknown as [string, any];
    expect(url).toBe("https://jobs.usamif.com/api/v1/auth/extension/profile/");
    expect(init.headers.Authorization).toBe("ExtToken eck_secret");
    expect(JSON.stringify(res)).not.toContain("eck_secret");
  });

  it.each([
    ["another extension", { type: "ecareer:profile" }, tabSender("https://boards.greenhouse.io/x", "other-ext")],
    ["a non-ATS page", { type: "ecareer:profile" }, tabSender("https://evil.example/")],
    ["an http ATS page", { type: "ecareer:profile" }, tabSender("http://boards.greenhouse.io/x")],
    ["a look-alike host", { type: "ecareer:profile" }, tabSender("https://boards.greenhouse.io.evil.io/x")],
    ["no tab (extension page or worker)", { type: "ecareer:profile" }, { id: "ext-id", url: "https://boards.greenhouse.io/x" }],
    ["an unknown message type", { type: "ecareer:token" }, tabSender("https://boards.greenhouse.io/x")],
    ["a message with no type", {}, tabSender("https://boards.greenhouse.io/x")],
  ])("ignores %s", async (_n, msg, sender) => {
    const w = await loadWorker();
    expect(await w.send(msg, sender)).toBe("ignored");
    expect(w.fetchMock).not.toHaveBeenCalled();
  });

  it("confirm sends the sender's own host, never one the page supplies", async () => {
    const w = await loadWorker();
    await w.send({ type: "ecareer:confirm", host: "evil.example" }, tabSender("https://jobs.lever.co/acme/1/thanks"));
    const [url, init] = w.fetchMock.mock.calls[0] as unknown as [string, any];
    expect(url).toBe("https://jobs.usamif.com/api/v1/jobs/apply-clicks/confirm/");
    expect(JSON.parse(init.body)).toEqual({ host: "jobs.lever.co" });
  });

  it("forgets the token when the site says it is revoked, and does nothing without a token", async () => {
    const w = await loadWorker();
    w.fetchMock.mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({}) } as any);
    const res = (await w.send({ type: "ecareer:profile" }, tabSender("https://jobs.lever.co/a"))) as any;
    expect(res.reason).toBe("token_invalid");
    expect(w.store.eck_token).toBeUndefined();
    const res2 = (await w.send({ type: "ecareer:profile" }, tabSender("https://jobs.lever.co/a"))) as any;
    expect(res2.reason).toBe("not_connected");
    expect(w.fetchMock).toHaveBeenCalledTimes(1);
  });
});
