/**
 * Pre-fill for the public application forms of Workable, SmartRecruiters and Teamtailor, from saved fixtures
 * (no network). The extension fills text fields only, hints where the CV goes, and never submits, clicks a
 * checkbox, or touches a captcha or password field.
 */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { describe, expect, it } from "vitest";

const extDir = path.resolve(__dirname, "../../../../browser-extension");
const req = createRequire(import.meta.url);
const common = req(path.join(extDir, "ats-common.js"));
const { SELECTORS } = req(path.join(extDir, "ats-selectors.js"));

const profile = {
  name: "Mona Ali Hassan", first_name: "Mona", last_name: "Ali Hassan", email: "mona@example.com",
  phone: "+20 100 000 0000", linkedin_url: "https://linkedin.com/in/mona", portfolio_url: "https://mona.example",
  location: "Cairo", current_role: "Backend Engineer",
};

function load(name: string): Document {
  document.body.innerHTML = readFileSync(path.join(extDir, "fixtures", `apply-${name}.html`), "utf8");
  return document;
}
const val = (sel: string) => (document.querySelector(sel) as HTMLInputElement).value;

function run(ats: "workable" | "smartrecruiters" | "teamtailor") {
  const doc = load(ats);
  let submitted = false;
  let clicked = false;
  doc.getElementById("application")!.addEventListener("submit", () => { submitted = true; });
  doc.getElementById("submit")!.addEventListener("click", () => { clicked = true; });
  const filled: string[] = common.fillForm(doc, SELECTORS[ats].selectors, profile);
  return { doc, filled, submitted: () => submitted, clicked: () => clicked };
}

describe("ATS application forms (Workable, SmartRecruiters, Teamtailor)", () => {
  it("Workable: fills name, email, phone, location, LinkedIn, website", () => {
    const r = run("workable");
    expect(r.filled.sort()).toEqual(
      ["email", "first_name", "last_name", "linkedin", "location", "phone", "portfolio"].sort());
    expect(val('input[name="phone"]')).toBe("+20 100 000 0000");
    expect(val('input[name="linkedin"]')).toBe("https://linkedin.com/in/mona");
    expect(val('input[name="website"]')).toBe("https://mona.example");
  });

  it("SmartRecruiters: fills name, email, phone, city, LinkedIn, website", () => {
    const r = run("smartrecruiters");
    expect(r.filled.sort()).toEqual(
      ["email", "first_name", "last_name", "linkedin", "location", "phone", "portfolio"].sort());
    expect(val('input[name="phoneNumber"]')).toBe("+20 100 000 0000");
    expect(val('input[name="linkedInUrl"]')).toBe("https://linkedin.com/in/mona");
  });

  it("Teamtailor: fills name, email, phone, LinkedIn, portfolio", () => {
    const r = run("teamtailor");
    expect(r.filled.sort()).toEqual(["email", "first_name", "last_name", "linkedin", "phone", "portfolio"].sort());
    expect(val('input[name="candidate[phone]"]')).toBe("+20 100 000 0000");
  });

  it.each(["workable", "smartrecruiters", "teamtailor"] as const)("%s: never submits, never clicks", (ats) => {
    const r = run(ats);
    expect(r.submitted()).toBe(false);
    expect(r.clicked()).toBe(false);
  });

  it.each(["workable", "smartrecruiters", "teamtailor"] as const)(
    "%s: leaves the CV input, captcha and password fields alone and puts a hint by the CV input", (ats) => {
      const r = run(ats);
      const file = r.doc.querySelector('input[type="file"]') as HTMLInputElement;
      expect(file.value).toBe("");
      const hint = file.parentElement!.querySelector("[data-ecareer-hint='resume']");
      expect(hint?.textContent).toMatch(/attach your CV/i);
      for (const sel of ['input[name="captcha_token"]', 'input[name="hcaptcha"]', 'input[name="captcha_answer"]',
        'input[type="password"]']) {
        const el = r.doc.querySelector(sel) as HTMLInputElement | null;
        if (el) expect(el.value).toBe("");
      }
      const consent = r.doc.querySelector('input[type="checkbox"]') as HTMLInputElement | null;
      if (consent) expect(consent.checked).toBe(false);
    });

  it("a selector that points at a captcha, password or checkbox control is skipped", () => {
    const doc = load("workable");
    expect(common.findField(doc, ['input[name="captcha_token"]'])).toBeNull();
    expect(common.findField(doc, ['input[type="password"]'])).toBeNull();
    expect(common.findField(doc, ['input[type="checkbox"]'])).toBeNull();
    expect(common.findField(doc, ['input[type="file"]'])).toBeNull();
  });

  it("does not invent a phone or LinkedIn the profile does not have, and does not repeat the hint", () => {
    const doc = load("teamtailor");
    const filled: string[] = common.fillForm(doc, SELECTORS.teamtailor.selectors, { first_name: "Mona", email: "m@x.com" });
    expect(filled).not.toContain("phone");
    expect(val('input[name="candidate[phone]"]')).toBe("");
    common.fillForm(doc, SELECTORS.teamtailor.selectors, { first_name: "Mona" });
    expect(doc.querySelectorAll("[data-ecareer-hint]").length).toBe(1);
  });

  it("manifest: narrow apply-page patterns, no auto-submit code in the content scripts", () => {
    const manifest = JSON.parse(readFileSync(path.join(extDir, "manifest.json"), "utf8"));
    const all = manifest.content_scripts.filter((c: { js: string[] }) => c.js.includes("content-ats.js"));
    const matches: string[] = all.flatMap((c: { matches: string[] }) => c.matches);
    expect(matches).toContain("https://apply.workable.com/*/j/*");
    expect(matches).toContain("https://*.teamtailor.com/jobs/*");
    expect(matches).not.toContain("https://jobs.smartrecruiters.com/*");
    expect(matches).toContain("https://jobs.smartrecruiters.com/oneclick-ui/*");
    for (const f of ["ats-common.js", "content-ats.js"]) {
      expect(readFileSync(path.join(extDir, f), "utf8")).not.toMatch(/\.submit\(|\.click\(|requestSubmit|dispatchEvent\(new (?:\w+\.)?Event\("submit"/);
    }
  });
});
