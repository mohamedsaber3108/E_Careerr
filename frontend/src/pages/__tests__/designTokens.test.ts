/**
 * Static guard (DESIGN_SYSTEM.md section 2): owned pages use design tokens, not
 * palette classes, white/black utilities or literal colours, so dark and light
 * both work. Hex fallbacks passed to cssVar() are allowed.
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

const PALETTE = /\b(?:bg|text|border|ring|from|to|via|fill|stroke|divide|placeholder)-(?:white|black|gray|slate|zinc|neutral|stone|red|green|blue|yellow|orange|amber|emerald|indigo|purple|pink|violet|sky|teal|cyan|rose|lime|fuchsia)(?:-[0-9]{2,3})?(?:\/[0-9]+)?\b|#[0-9a-fA-F]{3,8}\b|\brgba?\(/;

describe("owned pages use design tokens only", () => {
  for (const name of OWNED) {
    it(name, () => {
      const lines = readFileSync(join(__dirname, "..", `${name}.tsx`), "utf8").split("\n");
      const bad = lines
        .map((l, i) => ({ l, n: i + 1 }))
        .filter(({ l }) => !l.includes("cssVar(") && !l.trim().startsWith("//") && !l.trim().startsWith("*") && PALETTE.test(l))
        .map(({ n }) => n);
      expect(bad).toEqual([]);
    });
  }
});
