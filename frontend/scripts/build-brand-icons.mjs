// Builds every USAM Jobs icon from one source: public/favicon.svg.
// Run by hand after changing the mark:  node scripts/build-brand-icons.mjs
// Needs a Playwright Chromium (CHROMIUM_PATH may point to one). Output is committed.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const pub = path.join(root, "public");
const TEAL = "#0A3836";
const PAPER = "#F8F6F1";
const U = `<path d="M20 13V33a12 12 0 0 0 24 0V13" fill="none" stroke="${PAPER}" stroke-width="12"/>`;

// Tab icon: rounded tile. Full-bleed: square tile (iOS and Android crop it themselves).
const tile = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="${TEAL}"/>${U}</svg>`;
const square = (scale) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" fill="${TEAL}"/>` +
  `<g transform="translate(32 32) scale(${scale}) translate(-32 -32)">${U}</g></svg>`;

const fontFile = path.join(root, "node_modules/@fontsource/inter/files/inter-latin-700-normal.woff2");
const font = fs.readFileSync(fontFile).toString("base64");
const css = `@font-face{font-family:InterB;font-weight:700;src:url(data:font/woff2;base64,${font})}
html,body{margin:0;padding:0;background:transparent}`;
const uri = (svg) => "data:image/svg+xml;base64," + Buffer.from(svg).toString("base64");

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const page = await browser.newPage({ deviceScaleFactor: 1 });

async function shot(html, width, height, out) {
  await page.setViewportSize({ width, height });
  await page.setContent(`<html><head><style>${css}</style></head><body>${html}</body></html>`);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => [...document.images].every((i) => i.complete));
  const buf = await page.screenshot({ omitBackground: true, clip: { x: 0, y: 0, width, height } });
  if (out) fs.writeFileSync(path.join(pub, out), buf);
  return buf;
}
const icon = (svg, size, out) =>
  shot(`<img src="${uri(svg)}" width="${size}" height="${size}" style="display:block">`, size, size, out);

fs.mkdirSync(path.join(pub, "icons"), { recursive: true });
await icon(square(0.78), 180, "apple-touch-icon.png");
await icon(tile, 192, "icons/icon-192.png");
await icon(tile, 512, "icons/icon-512.png");
await icon(square(0.62), 512, "icons/icon-maskable-512.png"); // mark inside the 80% safe zone

// favicon.ico with 16/32/48 PNG frames.
const frames = [16, 32, 48];
const pngs = [];
for (const s of frames) pngs.push(await icon(tile, s));
const head = Buffer.alloc(6 + 16 * frames.length);
head.writeUInt16LE(0, 0);
head.writeUInt16LE(1, 2);
head.writeUInt16LE(frames.length, 4);
let offset = head.length;
frames.forEach((s, i) => {
  const e = 6 + 16 * i;
  head.writeUInt8(s, e);
  head.writeUInt8(s, e + 1);
  head.writeUInt16LE(1, e + 4);
  head.writeUInt16LE(32, e + 6);
  head.writeUInt32LE(pngs[i].length, e + 8);
  head.writeUInt32LE(offset, e + 12);
  offset += pngs[i].length;
});
fs.writeFileSync(path.join(pub, "favicon.ico"), Buffer.concat([head, ...pngs]));

// Social card 1200x630 and the email header (2x for a 40px-high image).
const word = (px, color) => `<span style="font:700 ${px}px InterB;color:${color};letter-spacing:-0.01em">USAM Jobs</span>`;
await shot(
  `<div style="width:1200px;height:630px;background:${TEAL};display:flex;align-items:center;justify-content:center;gap:48px">
     <img src="${uri(tile)}" width="220" height="220" style="box-shadow:0 0 0 4px #2DBE92;border-radius:48px">
     ${word(120, PAPER)}</div>`,
  1200, 630, "og-image-v2.png",
);
await shot(
  `<div style="height:80px;display:inline-flex;align-items:center;gap:18px">
     <img src="${uri(tile)}" width="72" height="72">${word(46, TEAL)}</div>`,
  360, 80, "brand/usam-jobs-email-logo.png",
);

await browser.close();
console.log("brand icons written to", pub);
