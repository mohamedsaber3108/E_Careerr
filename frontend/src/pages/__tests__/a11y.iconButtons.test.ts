/**
 * Static guard: every icon-only <button>/<Button> on the owned pages carries an
 * accessible name (aria-label, aria-labelledby, title or sr-only text). The
 * visible focus ring comes from the global :focus-visible rule in index.css.
 */
import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { join } from "node:path";

const OWNED = [
  "About", "Contact", "Features", "legal/LegalCenter", "legal/PolicyPage", "PrivacyCenter", "Dashboard",
  "ProfilePage", "Settings", "Applications", "SavedJobs", "Notifications", "NotificationPreferences",
  "ResumeBuilder", "InterviewPractice", "CodingPractice", "TalentScore", "SalaryInsights", "CoverLetters",
  "Companies", "CompanyProfile", "CareerGraph", "SkillsExplorer", "Assessments", "Recommendations", "ForYou",
  "Alerts", "ResetPassword", "employer/EmployerDashboard", "employer/EmployerRegister",
  "employer/JobPostingForm", "employer/Applicants", "employer/TalentSearch", "employer/TalentPools",
  "employer/Team", "employer/EmployerAnalytics", "employer/EmployerBilling", "employer/CompanySettings",
];

function tagEnd(s: string, from: number): number {
  let depth = 0;
  let quote: string | null = null;
  for (let j = from; j < s.length; j++) {
    const c = s[j];
    if (quote) {
      if (c === quote && s[j - 1] !== "\\") quote = null;
    } else if (depth === 0 && (c === '"' || c === "'")) quote = c;
    else if (c === "{") depth++;
    else if (c === "}") depth--;
    else if (c === ">" && depth === 0) return j;
  }
  return -1;
}

function unnamedIconButtons(src: string): number[] {
  const lines: number[] = [];
  const re = /<(button|Button)\b/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(src))) {
    const end = tagEnd(src, re.lastIndex);
    if (end < 0 || src[end - 1] === "/") continue;
    const close = src.indexOf(`</${m[1]}>`, end);
    const tag = src.slice(m.index, end + 1);
    const body = src.slice(end + 1, close);
    if (/aria-label|aria-labelledby|\btitle=|sr-only/.test(tag + body)) continue;
    let b = body.replace(/<[A-Z][A-Za-z0-9]*\b[^<>]*?\/>/g, "").replace(/<[a-z]+\b[^<>]*?\/>/g, "");
    if (/\bt\(|isAr|\{\s*[A-Za-z_.]+\s*\}/.test(b)) continue;
    b = b.replace(/<[^<>]*>/g, " ").replace(/&times;/g, "x");
    if (!/[A-Za-z\u0600-\u06FF0-9]/.test(b)) lines.push(src.slice(0, m.index).split("\n").length);
  }
  return lines;
}

describe("icon-only buttons have an accessible name", () => {
  for (const name of OWNED) {
    it(name, () => {
      const src = readFileSync(join(__dirname, "..", `${name}.tsx`), "utf8");
      expect(unnamedIconButtons(src)).toEqual([]);
    });
  }
});
