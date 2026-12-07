import { describe, expect, it } from "vitest";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

const root = path.resolve(__dirname, "../../..");
const pub = path.join(root, "public");
const read = (p: string) => readFileSync(path.join(root, p), "utf8");
const pngSize = (p: string) => {
  const b = readFileSync(path.join(pub, p));
  return [b.readUInt32BE(16), b.readUInt32BE(20)];
};
const OLD = ["/logo.svg", "/logo.png", "/logo-dark.png", "/logo-usam.png"];

describe("brand icon v2", () => {
  it("index.html wires the new icons with cache busting", () => {
    const html = read("index.html");
    expect(html).toContain('href="/favicon.svg?v=2"');
    expect(html).toContain('href="/favicon.ico?v=2"');
    expect(html).toContain('href="/apple-touch-icon.png?v=2"');
    expect(html).toContain('href="/manifest.json?v=2"');
    expect(html).toContain("og-image-v2.png");
    for (const old of OLD) expect(html).not.toContain(`"${old}"`);
  });

  it("every generated file exists at the right size", () => {
    expect(pngSize("apple-touch-icon.png")).toEqual([180, 180]);
    expect(pngSize("icons/icon-192.png")).toEqual([192, 192]);
    expect(pngSize("icons/icon-512.png")).toEqual([512, 512]);
    expect(pngSize("icons/icon-maskable-512.png")).toEqual([512, 512]);
    expect(pngSize("og-image-v2.png")).toEqual([1200, 630]);
    expect(pngSize("brand/usam-jobs-email-logo.png")).toEqual([360, 80]);
  });

  it("favicon.ico holds 16, 32 and 48 px frames", () => {
    const ico = readFileSync(path.join(pub, "favicon.ico"));
    expect(ico.readUInt16LE(2)).toBe(1);
    expect(ico.readUInt16LE(4)).toBe(3);
    expect([0, 1, 2].map((i) => ico.readUInt8(6 + 16 * i))).toEqual([16, 32, 48]);
  });

  it("the manifest uses the brand name, colour and existing icons", () => {
    const m = JSON.parse(read("public/manifest.json"));
    expect(m.name).toBe("USAM Jobs");
    expect(m.short_name).toBe("USAM Jobs");
    expect(m.theme_color).toBe("#0A3836");
    expect(m.icons.some((i: { purpose: string }) => i.purpose === "maskable")).toBe(true);
    for (const i of [...m.icons, ...m.shortcuts.flatMap((s: { icons: unknown[] }) => s.icons)] as { src: string }[]) {
      expect(existsSync(path.join(pub, i.src.split("?")[0]))).toBe(true);
    }
  });

  it("no source file still points at the removed icons", () => {
    const hits: string[] = [];
    const walk = (dir: string) => {
      for (const f of readdirSync(dir)) {
        const p = path.join(dir, f);
        if (statSync(p).isDirectory()) walk(p);
        else if (/\.(tsx?|css|html)$/.test(f) && !p.includes("__tests__")) {
          const t = readFileSync(p, "utf8");
          for (const old of OLD) if (t.includes(`"${old}"`) || t.includes(`}${old}\``)) hits.push(`${p}: ${old}`);
        }
      }
    };
    walk(path.join(root, "src"));
    expect(hits).toEqual([]);
  });
});
