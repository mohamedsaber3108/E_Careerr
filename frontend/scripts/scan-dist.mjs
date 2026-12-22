// Scan the production build for things that must not ship: source maps, key-looking strings, server env names,
// local addresses, dev-only code. Usage: node scripts/scan-dist.mjs [dist]. Exit 1 when a rule fails.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const dist = process.argv[2] ?? "dist";
const RULES = [
  ["AWS access key", /AKIA[0-9A-Z]{16}/],
  ["secret-key style token", /\bsk-[A-Za-z0-9_-]{20,}/],
  ["Stripe live key", /\b[spr]k_live_[A-Za-z0-9]{10,}/],
  ["private key block", /-----BEGIN [A-Z ]*PRIVATE KEY-----/],
  ["Google API key", /AIza[0-9A-Za-z_-]{35}/],
  ["GitHub token", /\bgh[pousr]_[A-Za-z0-9]{30,}/],
  ["Slack token", /\bxox[baprs]-[A-Za-z0-9-]{10,}/],
  ["JWT", /eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}/],
  ["server env name", /\b(AWS_SECRET_ACCESS_KEY|DJANGO_SECRET_KEY|SECRET_KEY|FIELD_ENCRYPTION_KEY|DATABASE_URL|REDIS_URL|TYPESENSE_API_KEY|SENTRY_DSN|ANTHROPIC_API_KEY|OPENAI_API_KEY|BEDROCK)\b/],
  ["local address with a port (a dev API default)", /https?:\/\/(localhost|127\.0\.0\.1|0\.0\.0\.0):\d+/],
  ["query-devtools", /ReactQueryDevtools/],
  ["development-only page (Rasheed lab)", /rasheed-lab/],
];

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* walk(p);
    else yield p;
  }
}

const problems = [];
for (const file of walk(dist)) {
  if (file.endsWith(".map")) problems.push(`source map shipped: ${file}`);
  if (!/\.(js|css|html|json|txt|webmanifest)$/.test(file)) continue;
  const text = readFileSync(file, "utf8");
  if (/\/\/# sourceMappingURL=/.test(text)) problems.push(`sourceMappingURL in ${file}`);
  for (const [label, re] of RULES) {
    const m = text.match(re);
    if (m) problems.push(`${label} in ${file}: ${m[0].slice(0, 6)}...`);
  }
}
if (problems.length) {
  console.error(problems.join("\n"));
  process.exit(1);
}
console.log("dist scan clean");
