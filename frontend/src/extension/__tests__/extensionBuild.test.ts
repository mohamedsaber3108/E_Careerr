/**
 * browser-extension/build.mjs: the manifest guard, the version rule and the zip. Works on a temporary copy of the
 * extension folder, so nothing in the repo changes.
 */
import { cpSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { inflateRawSync } from "node:zlib";
import { createRequire } from "node:module";
import { describe, expect, it } from "vitest";

const extDir = path.resolve(__dirname, "../../../../browser-extension");
// build.mjs is a plain Node ES module with no dependencies; Node 22 can require() it.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const b: any = createRequire(import.meta.url)(path.join(extDir, "build.mjs"));

const manifest = () => JSON.parse(readFileSync(path.join(extDir, "manifest.json"), "utf8"));

function copyOfExtension() {
  const dir = mkdtempSync(path.join(tmpdir(), "ext-build-"));
  cpSync(extDir, dir, { recursive: true });
  return dir;
}

/** Read a zip written by build.mjs: names, bytes and a CRC check. */
function readZip(file: string): Record<string, Buffer> {
  const buf = readFileSync(file);
  const end = buf.lastIndexOf(Buffer.from([0x50, 0x4b, 0x05, 0x06]));
  const count = buf.readUInt16LE(end + 10);
  let p = buf.readUInt32LE(end + 16);
  const out: Record<string, Buffer> = {};
  for (let i = 0; i < count; i++) {
    expect(buf.readUInt32LE(p)).toBe(0x02014b50);
    const crc = buf.readUInt32LE(p + 16), packed = buf.readUInt32LE(p + 20), size = buf.readUInt32LE(p + 24);
    const nameLen = buf.readUInt16LE(p + 28), localAt = buf.readUInt32LE(p + 42);
    const name = buf.subarray(p + 46, p + 46 + nameLen).toString("utf8");
    const dataAt = localAt + 30 + buf.readUInt16LE(localAt + 26) + buf.readUInt16LE(localAt + 28);
    const data = inflateRawSync(buf.subarray(dataAt, dataAt + packed));
    expect(data.length).toBe(size);
    expect(b.crc32 ? b.crc32(data) : crc).toBe(crc);
    out[name] = data;
    p += 46 + nameLen;
  }
  return out;
}

describe("manifest guard", () => {
  it("passes the reviewed manifest", () => {
    expect(b.checkManifest(manifest())).toEqual([]);
  });

  it.each([
    ["an extra permission", (m: any) => { m.permissions.push("tabs"); }, /permissions must be exactly/],
    ["activeTab", (m: any) => { m.permissions.push("activeTab"); }, /permissions must be exactly/],
    ["all urls as host permission", (m: any) => { m.host_permissions = ["<all_urls>"]; }, /host_permissions must be exactly/],
    ["a second host permission", (m: any) => { m.host_permissions.push("https://boards.greenhouse.io/*"); }, /host_permissions must be exactly/],
    ["a dev host in a match", (m: any) => { m.content_scripts[0].matches.push("https://localhost/*"); }, /not in the reviewed list/],
    ["an http match", (m: any) => { m.content_scripts[0].matches.push("http://jobs.lever.co/*"); }, /must be https/],
    ["an unlisted site", (m: any) => { m.content_scripts[0].matches.push("https://evil.example/*"); }, /not in the reviewed list/],
    ["a wildcard host", (m: any) => { m.content_scripts[0].matches.push("https://*/*"); }, /not in the reviewed list|https:\/\/\*\/\*/],
    ["a looser CSP", (m: any) => { m.content_security_policy.extension_pages += " 'unsafe-eval'"; }, /reviewed policy/],
    ["no CSP", (m: any) => { delete m.content_security_policy; }, /reviewed policy/],
    ["web_accessible_resources", (m: any) => { m.web_accessible_resources = [{ resources: ["a.js"], matches: ["https://jobs.usamif.com/*"] }]; }, /"web_accessible_resources" is not allowed/],
    ["externally_connectable", (m: any) => { m.externally_connectable = { matches: ["https://jobs.usamif.com/*"] }; }, /externally_connectable/],
    ["optional permissions", (m: any) => { m.optional_permissions = ["history"]; }, /optional_permissions/],
    ["a remote content script", (m: any) => { m.content_scripts[0].js.push("https://cdn.example/x.js"); }, /remote/],
    ["manifest v2", (m: any) => { m.manifest_version = 2; }, /manifest_version/],
    ["a bad version", (m: any) => { m.version = "1.0"; }, /version/],
  ])("fails on %s", (_name, mutate, expected) => {
    const m = manifest();
    mutate(m);
    const errors: string[] = b.checkManifest(m);
    expect(errors.length).toBeGreaterThan(0);
    expect(errors.join("\n")).toMatch(expected);
  });
});

describe("icons", () => {
  const sizes = () => Object.keys(manifest().icons);

  it("the shipped icons are the real logo at 16, 48 and 128 px with an alpha channel", () => {
    expect(sizes()).toEqual(["16", "48", "128"]);
    expect(b.checkIcons(extDir, manifest())).toEqual([]);
    const big = readFileSync(path.join(extDir, "icons/icon128.png"));
    expect(big.length).toBeGreaterThanOrEqual(1024);
    expect(big[25]).toBe(6); // RGBA
  });

  it("fails the build on a placeholder 128 px icon, a wrong size, a non-PNG and an opaque icon", () => {
    const dir = copyOfExtension();
    const png = (name: string) => path.join(dir, "icons", name);
    writeFileSync(png("icon128.png"), readFileSync(png("icon16.png"))); // 16 px file under the 128 name
    let errors: string[] = b.checkIcons(dir, JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8")));
    expect(errors.join("\n")).toMatch(/is 16x16, the manifest says 128x128/);
    expect(errors.join("\n")).toMatch(/placeholder/);
    writeFileSync(png("icon48.png"), "not a png at all, just text that is long enough to pass the length check ok");
    errors = b.checkIcons(dir, JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8")));
    expect(errors.join("\n")).toMatch(/icon48.png is not a PNG/);
    const opaque = Buffer.from(readFileSync(png("icon16.png")));
    opaque[25] = 2; // RGB, no alpha
    writeFileSync(png("icon16.png"), opaque);
    errors = b.checkIcons(dir, JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8")));
    expect(errors.join("\n")).toMatch(/no alpha channel/);
    expect(() => b.run(["--check"], dir)).toThrow(/Manifest check failed/);
  });
});

describe("version rule", () => {
  it.each([
    ["1.2.3", "patch", "1.2.4"], ["1.2.3", "minor", "1.3.0"], ["1.2.3", "major", "2.0.0"], ["1.2.3", "1.4.0", "1.4.0"],
  ])("%s %s gives %s", (cur, how, want) => expect(b.nextVersion(cur, how)).toBe(want));

  it("refuses a version that does not go up and an unknown word", () => {
    expect(() => b.nextVersion("1.2.3", "1.2.3")).toThrow(/higher/);
    expect(() => b.nextVersion("1.2.3", "1.0.0")).toThrow(/higher/);
    expect(() => b.nextVersion("1.2.3", "big")).toThrow(/patch, minor, major/);
  });

  it("puts the newest changelog entry on top", () => {
    const out = b.addChangelogEntry("# Changelog\n\n## 0.1.0 (2026-12-06)\n\n- first\n", "0.2.0", "Fixed a thing", "2026-12-20");
    expect(out.indexOf("## 0.2.0 (2026-12-20)")).toBeLessThan(out.indexOf("## 0.1.0"));
    expect(out).toContain("- Fixed a thing");
  });
});

describe("package build", () => {
  it("zips only the runtime files: no tests, fixtures, docs or the build script", () => {
    const dir = copyOfExtension();
    const r = b.run(["--out", path.join(dir, "out")], dir);
    expect(r.version).toBe(manifest().version);
    const files = readZip(r.outFile);
    const names = Object.keys(files).sort();
    expect(names).toContain("manifest.json");
    expect(names).toContain("background.js");
    expect(names).toContain("icons/icon128.png");
    for (const n of names) {
      expect(n).not.toMatch(/fixtures|\.md$|build\.mjs|test|dist\/|\.gitignore/);
    }
    expect(names.filter((n) => n.endsWith(".js")).length).toBe(11);
    expect(JSON.parse(files["manifest.json"].toString()).version).toBe(manifest().version);
    expect(r.bytes).toBeGreaterThan(5000);
  });

  it("makes the same bytes from the same sources", () => {
    const dir = copyOfExtension();
    const a = b.run(["--out", path.join(dir, "o1")], dir);
    const c = b.run(["--out", path.join(dir, "o2")], dir);
    expect(readFileSync(a.outFile).equals(readFileSync(c.outFile))).toBe(true);
  });

  it("--bump raises the version, adds a changelog entry and builds that version", () => {
    const dir = copyOfExtension();
    const r = b.run(["--bump", "patch", "--note", "Fix the thing", "--out", path.join(dir, "out")], dir);
    const [x, y, z] = manifest().version.split(".").map(Number);
    expect(r.version).toBe(`${x}.${y}.${z + 1}`);
    expect(JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8")).version).toBe(r.version);
    expect(readFileSync(path.join(dir, "CHANGELOG.md"), "utf8")).toMatch(new RegExp(`## ${r.version} \\(\\d{4}-\\d{2}-\\d{2}\\)\\n\\n- Fix the thing`));
    expect(path.basename(r.outFile)).toBe(`ecareer-extension-${r.version}.zip`);
    expect(readFileSync(path.join(extDir, "manifest.json"), "utf8")).toContain(`"version": "${manifest().version}"`);
  });

  it("--bump without a note fails, and a build without a changelog entry fails", () => {
    const dir = copyOfExtension();
    expect(() => b.run(["--bump", "patch", "--out", path.join(dir, "o")], dir)).toThrow(/--note/);
    writeFileSync(path.join(dir, "CHANGELOG.md"), "# Changelog\n");
    expect(() => b.run(["--out", path.join(dir, "o")], dir)).toThrow(/no entry/);
  });

  it("fails the build on a dev host or wider permissions, and writes no zip", () => {
    for (const mutate of [
      (m: any) => { m.content_scripts[0].matches.push("https://localhost/*"); },
      (m: any) => { m.permissions = ["storage", "tabs"]; },
    ]) {
      const dir = copyOfExtension();
      const m = JSON.parse(readFileSync(path.join(dir, "manifest.json"), "utf8"));
      mutate(m);
      writeFileSync(path.join(dir, "manifest.json"), JSON.stringify(m));
      expect(() => b.run(["--out", path.join(dir, "out")], dir)).toThrow(/Manifest check failed/);
      expect(existsSync(path.join(dir, "out"))).toBe(false);
    }
  });

  it("fails when a script names a local host or a referenced file is missing", () => {
    let dir = copyOfExtension();
    writeFileSync(path.join(dir, "background.js"), 'const API = "http://localhost:8000/api";\n');
    expect(() => b.run(["--check"], dir)).toThrow(/dev or local host/);
    dir = copyOfExtension();
    writeFileSync(path.join(dir, "manifest.json"), readFileSync(path.join(dir, "manifest.json"), "utf8").replace("content-lever.js", "content-gone.js"));
    expect(() => b.run(["--check"], dir)).toThrow(/missing file/);
  });
});
