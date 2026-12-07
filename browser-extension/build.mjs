#!/usr/bin/env node
/**
 * Build a store package of the E-Career browser extension. No dependencies: Node 20+ only.
 *
 *   node build.mjs                          check the manifest and build the current version
 *   node build.mjs --bump patch|minor|major bump manifest.json first (needs --note)
 *   node build.mjs --bump 1.2.0 --note "What changed"
 *   node build.mjs --out /some/dir          where the zip goes (default: $KIROCREW_SCRATCH, else ./dist)
 *   node build.mjs --check                  only run the manifest checks
 *
 * One zip serves the Chrome Web Store and Edge Add-ons (both take a Manifest V3 package). Tests, fixtures, docs
 * and this script are left out. The build FAILS if the manifest asks for more than the reviewed list below
 * (see SECURITY_REVIEW.md): wider permissions, a dev host, an http host, or an unlisted site.
 */
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { crc32 as zlibCrc32, deflateRawSync } from "node:zlib";

const here = path.dirname(fileURLToPath(import.meta.url));

// The reviewed list. Change it only together with SECURITY_REVIEW.md and STORE_LISTING.md.
export const ALLOWED_PERMISSIONS = ["storage"];
export const ALLOWED_HOST_PERMISSIONS = ["https://jobs.usamif.com/*"];
export const ALLOWED_MATCH_HOSTS = [
  "boards.greenhouse.io", "job-boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com", "apply.workable.com",
  "jobs.smartrecruiters.com", "*.teamtailor.com", "*.recruitee.com", "*.myworkdayjobs.com", "*.icims.com",
  "jobs.usamif.com",
];
export const REQUIRED_CSP =
  "script-src 'self'; object-src 'self'; base-uri 'none'; connect-src https://jobs.usamif.com";
const FORBIDDEN_KEYS = ["optional_permissions", "optional_host_permissions", "web_accessible_resources",
  "externally_connectable", "update_url", "key", "oauth2", "commands", "devtools_page", "chrome_url_overrides"];
const DEV_PATTERN = /\blocalhost\b|127\.\d+\.\d+\.\d+|0\.0\.0\.0|\[::1\]|:\/\/[^\/"'\s:]*\.(?:local|test|example|invalid)\b|ngrok|:\/\/[^\/"'\s]+:\d{2,5}(?:\/|"|'|$)/i;

export const MIN_ICON_128_BYTES = 1024;

// Packaged files: exactly these (plus what the manifest references, checked below).
const INCLUDE = [/^manifest\.json$/, /^background\.js$/, /^popup\.(html|js)$/, /^ats-[a-z-]+\.js$/,
  /^content-[a-z-]+\.js$/, /^icons\/[a-z0-9]+\.png$/];

/** Problems with a manifest against the reviewed list. Empty array means it passes. */
export function checkManifest(m) {
  const errors = [];
  const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
  if (m.manifest_version !== 3) errors.push("manifest_version must be 3");
  if (!/^\d+\.\d+\.\d+$/.test(m.version || "")) errors.push(`version "${m.version}" must look like 1.2.3`);
  if (!eq(m.permissions, ALLOWED_PERMISSIONS)) {
    errors.push(`permissions must be exactly ${JSON.stringify(ALLOWED_PERMISSIONS)}, found ${JSON.stringify(m.permissions)}`);
  }
  if (!eq(m.host_permissions, ALLOWED_HOST_PERMISSIONS)) {
    errors.push(`host_permissions must be exactly ${JSON.stringify(ALLOWED_HOST_PERMISSIONS)}, found ${JSON.stringify(m.host_permissions)}`);
  }
  for (const k of FORBIDDEN_KEYS) if (k in m) errors.push(`manifest key "${k}" is not allowed`);
  const csp = m.content_security_policy && m.content_security_policy.extension_pages;
  if (csp !== REQUIRED_CSP) errors.push("content_security_policy.extension_pages differs from the reviewed policy");
  if (!m.background || m.background.service_worker !== "background.js") errors.push("background.service_worker must be background.js");
  for (const cs of m.content_scripts || []) {
    for (const match of cs.matches || []) {
      if (!match.startsWith("https://")) { errors.push(`match "${match}" must be https`); continue; }
      const host = match.slice("https://".length).split("/")[0];
      if (!ALLOWED_MATCH_HOSTS.includes(host)) errors.push(`match "${match}" is on a host that is not in the reviewed list`);
    }
    for (const j of cs.js || []) if (/^https?:/.test(j)) errors.push(`content script "${j}" is remote`);
  }
  const text = JSON.stringify(m);
  for (const bad of ["<all_urls>", "*://", "http://", "https://*/*"]) if (text.includes(bad)) errors.push(`manifest contains "${bad}"`);
  if (DEV_PATTERN.test(text.replace(/jobs\.usamif\.com/g, ""))) errors.push("manifest names a dev or local host");
  return errors;
}

/** Files that go into the zip, as sorted relative paths. */
export function collectFiles(dir) {
  const out = [];
  const walk = (rel) => {
    for (const name of readdirSync(path.join(dir, rel))) {
      const r = rel ? `${rel}/${name}` : name;
      if (statSync(path.join(dir, r)).isDirectory()) walk(r);
      else if (INCLUDE.some((re) => re.test(r))) out.push(r);
    }
  };
  walk("");
  return out.sort();
}

/** Referenced files that are missing, and source files that point at a dev host. */
export function checkFiles(dir, manifest, files) {
  const errors = [];
  const refs = new Set(["background.js", manifest.action && manifest.action.default_popup]);
  for (const cs of manifest.content_scripts || []) for (const j of cs.js || []) refs.add(j);
  for (const i of Object.values(manifest.icons || {})) refs.add(i);
  for (const i of Object.values((manifest.action && manifest.action.default_icon) || {})) refs.add(i);
  for (const r of refs) if (r && !existsSync(path.join(dir, r))) errors.push(`manifest references a missing file: ${r}`);
  errors.push(...checkIcons(dir, manifest));
  for (const f of files.filter((x) => x.endsWith(".js") || x.endsWith(".html"))) {
    const code = readFileSync(path.join(dir, f), "utf8")
      .replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "") // comments may name hosts
      .replace(/jobs\.usamif\.com/g, "");
    const hit = code.match(DEV_PATTERN);
    if (hit) errors.push(`${f} mentions a dev or local host (${hit[0]})`);
  }
  return errors;
}

/** Store icons: real PNGs of the stated size, with an alpha channel, and a 128 px icon that is not a blank placeholder. */
export function checkIcons(dir, manifest) {
  const errors = [];
  for (const [size, rel] of Object.entries(manifest.icons || {})) {
    const file = path.join(dir, rel);
    if (!existsSync(file)) continue; // reported as a missing file
    const buf = readFileSync(file);
    if (buf.length < 33 || buf.readUInt32BE(0) !== 0x89504e47 || buf.toString("ascii", 12, 16) !== "IHDR") {
      errors.push(`${rel} is not a PNG`);
      continue;
    }
    const w = buf.readUInt32BE(16), h = buf.readUInt32BE(20), colorType = buf[25];
    if (w !== Number(size) || h !== Number(size)) errors.push(`${rel} is ${w}x${h}, the manifest says ${size}x${size}`);
    if (colorType !== 6 && colorType !== 4) errors.push(`${rel} has no alpha channel (transparent background expected)`);
    if (Number(size) === 128 && buf.length < MIN_ICON_128_BYTES) {
      errors.push(`${rel} is only ${buf.length} bytes: a 128 px icon under ${MIN_ICON_128_BYTES} bytes is a placeholder`);
    }
  }
  return errors;
}

/** Bump "1.2.3" by patch, minor or major, or take an explicit x.y.z. */
export function nextVersion(current, how) {
  if (/^\d+\.\d+\.\d+$/.test(how)) {
    const to = how.split(".").map(Number);
    const from = current.split(".").map(Number);
    const newer = to[0] - from[0] || to[1] - from[1] || to[2] - from[2];
    if (newer <= 0) throw new Error(`new version ${how} must be higher than ${current}`);
    return how;
  }
  const [a, b, c] = current.split(".").map(Number);
  if (how === "major") return `${a + 1}.0.0`;
  if (how === "minor") return `${a}.${b + 1}.0`;
  if (how === "patch") return `${a}.${b}.${c + 1}`;
  throw new Error(`--bump takes patch, minor, major or x.y.z, got "${how}"`);
}

/** Put "## version (date)" and the note at the top of the changelog. */
export function addChangelogEntry(text, version, note, date) {
  const head = "# Changelog\n";
  const body = text.startsWith(head) ? text.slice(head.length) : text;
  return `${head}\n## ${version} (${date})\n\n- ${note}\n${body.startsWith("\n") ? body : "\n" + body}`;
}

// ── a minimal zip writer (deflate, fixed timestamps so the same sources give the same bytes) ──
const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
function crc32(buf) {
  if (typeof zlibCrc32 === "function") return zlibCrc32(buf) >>> 0;
  let c = 0xffffffff;
  for (const b of buf) c = CRC_TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

export function buildZip(entries) {
  const DOS_TIME = 0, DOS_DATE = (2026 - 1980) << 9 | 1 << 5 | 1; // 2026-01-01 00:00
  const locals = [], centrals = [];
  let offset = 0;
  for (const { name, data } of entries) {
    const nameBuf = Buffer.from(name, "utf8");
    const packed = deflateRawSync(data, { level: 9 });
    const crc = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0); local.writeUInt16LE(20, 4); local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(8, 8); local.writeUInt16LE(DOS_TIME, 10); local.writeUInt16LE(DOS_DATE, 12);
    local.writeUInt32LE(crc, 14); local.writeUInt32LE(packed.length, 18); local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    locals.push(local, nameBuf, packed);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0); central.writeUInt16LE(20, 4); central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8); central.writeUInt16LE(8, 10); central.writeUInt16LE(DOS_TIME, 12);
    central.writeUInt16LE(DOS_DATE, 14); central.writeUInt32LE(crc, 16); central.writeUInt32LE(packed.length, 20);
    central.writeUInt32LE(data.length, 24); central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE(offset, 42);
    centrals.push(central, nameBuf);
    offset += local.length + nameBuf.length + packed.length;
  }
  const centralBuf = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(entries.length, 8); end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralBuf.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, centralBuf, end]);
}

function parseArgs(argv) {
  const args = { bump: null, note: null, out: null, check: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--check") args.check = true;
    else if (a === "--bump" || a === "--note" || a === "--out") args[a.slice(2)] = argv[++i];
    else throw new Error(`unknown argument ${a}`);
  }
  return args;
}

export function run(argv, dir = here) {
  const args = parseArgs(argv);
  const manifestPath = path.join(dir, "manifest.json");
  let manifest = JSON.parse(readFileSync(manifestPath, "utf8"));

  const problems = checkManifest(manifest);
  const files = collectFiles(dir);
  problems.push(...checkFiles(dir, manifest, files));
  if (problems.length) throw new Error("Manifest check failed:\n - " + problems.join("\n - "));
  if (args.check) return { checked: true, version: manifest.version };

  if (args.bump) {
    if (!args.note) throw new Error("--bump needs --note \"what changed\" for the changelog");
    const version = nextVersion(manifest.version, args.bump);
    const text = readFileSync(manifestPath, "utf8").replace(/("version"\s*:\s*")[^"]+(")/, `$1${version}$2`);
    writeFileSync(manifestPath, text);
    const clPath = path.join(dir, "CHANGELOG.md");
    const cl = existsSync(clPath) ? readFileSync(clPath, "utf8") : "# Changelog\n";
    writeFileSync(clPath, addChangelogEntry(cl, version, args.note, new Date().toISOString().slice(0, 10)));
    manifest = JSON.parse(text);
  } else {
    const cl = existsSync(path.join(dir, "CHANGELOG.md")) ? readFileSync(path.join(dir, "CHANGELOG.md"), "utf8") : "";
    if (!cl.includes(`## ${manifest.version} `)) {
      throw new Error(`CHANGELOG.md has no entry for ${manifest.version}. Use --bump with --note, or add one.`);
    }
  }

  const entries = files.map((f) => ({ name: f, data: readFileSync(path.join(dir, f)) }));
  const zip = buildZip(entries);
  const outDir = args.out || process.env.KIROCREW_SCRATCH || path.join(dir, "dist");
  mkdirSync(outDir, { recursive: true });
  const outFile = path.join(outDir, `ecareer-extension-${manifest.version}.zip`);
  writeFileSync(outFile, zip);
  return { outFile, version: manifest.version, files: files.length, bytes: zip.length };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const r = run(process.argv.slice(2));
    console.log(r.outFile ? `Built ${r.outFile} (${r.files} files, ${r.bytes} bytes, version ${r.version})` : `Manifest checks passed for ${r.version}`);
  } catch (e) {
    console.error(String(e.message || e));
    process.exit(1);
  }
}
