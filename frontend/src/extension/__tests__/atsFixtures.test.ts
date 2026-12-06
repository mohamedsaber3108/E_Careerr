/**
 * Spec 06 task 5: the extension's field mapping against saved HTML fixtures (no network, no live site).
 * The shared module and selectors are plain scripts in /browser-extension, loaded here through require.
 */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { describe, expect, it } from "vitest";

const extDir = path.resolve(__dirname, "../../../../browser-extension");
const req = createRequire(import.meta.url);
const common = req(path.join(extDir, "ats-common.js"));
const { SELECTORS, detectAts } = req(path.join(extDir, "ats-selectors.js"));

const profile = {
  name: "Mona Ali Hassan", first_name: "Mona", last_name: "Ali Hassan", email: "mona@example.com",
  current_role: "Backend Engineer", location: "Cairo", portfolio_url: "https://mona.example",
};

function load(name: string): Document {
  document.body.innerHTML = readFileSync(path.join(extDir, "fixtures", `${name}.html`), "utf8");
  return document;
}
const val = (sel: string) => (document.querySelector(sel) as HTMLInputElement).value;

describe("browser extension ATS fixtures (spec 06 task 5)", () => {
  it("detects the six ATS hosts and ignores others", () => {
    expect(detectAts("apply.workable.com")).toBe("workable");
    expect(detectAts("jobs.smartrecruiters.com")).toBe("smartrecruiters");
    expect(detectAts("acme.teamtailor.com")).toBe("teamtailor");
    expect(detectAts("acme.recruitee.com")).toBe("recruitee");
    expect(detectAts("acme.wd5.myworkdayjobs.com")).toBe("workday");
    expect(detectAts("careers-acme.icims.com")).toBe("icims");
    expect(detectAts("myworkdayjobs.com.evil.io")).toBeNull();
    expect(detectAts("evilicims.org")).toBeNull();
    expect(detectAts("evilworkable.com")).toBeNull();
    expect(detectAts("teamtailor.com.evil.io")).toBeNull();
  });

  it("fills Workable and leaves the file input and submit button alone", () => {
    const doc = load("workable");
    let submitted = false;
    doc.getElementById("application")!.addEventListener("submit", () => { submitted = true; });
    const filled = common.fillForm(doc, SELECTORS.workable.selectors, profile);
    expect(filled).toEqual(expect.arrayContaining(["first_name", "last_name", "email", "location", "current_title"]));
    expect(val('input[name="firstname"]')).toBe("Mona");
    expect(val('input[name="lastname"]')).toBe("Ali Hassan");
    expect(val('input[name="headline"]')).toBe("Backend Engineer");
    expect(val('input[name="resume"]')).toBe("");
    expect(submitted).toBe(false);
  });

  it("fills SmartRecruiters", () => {
    const doc = load("smartrecruiters");
    common.fillForm(doc, SELECTORS.smartrecruiters.selectors, profile);
    expect(val('input[name="firstName"]')).toBe("Mona");
    expect(val('input[name="email"]')).toBe("mona@example.com");
    expect(val('input[name="city"]')).toBe("Cairo");
  });

  it("fills Workday by automation id and never submits or touches the file input", () => {
    const doc = load("workday");
    let submitted = false;
    doc.getElementById("application")!.addEventListener("submit", () => { submitted = true; });
    const filled = common.fillForm(doc, SELECTORS.workday.selectors, profile);
    expect(filled).toEqual(expect.arrayContaining(["first_name", "last_name", "email", "location"]));
    expect(val('input[data-automation-id="legalNameSection_firstName"]')).toBe("Mona");
    expect(val('input[data-automation-id="legalNameSection_lastName"]')).toBe("Ali Hassan");
    expect(val('input[data-automation-id="email"]')).toBe("mona@example.com");
    expect(val('input[data-automation-id="addressSection_city"]')).toBe("Cairo");
    expect(val('input[name="resume"]')).toBe("");
    expect(submitted).toBe(false);
  });

  it("fills iCIMS but keeps a first name the user already typed", () => {
    const doc = load("icims");
    let submitted = false;
    doc.getElementById("application")!.addEventListener("submit", () => { submitted = true; });
    const filled = common.fillForm(doc, SELECTORS.icims.selectors, profile);
    expect(filled).not.toContain("first_name");
    expect(val('input[name="firstName"]')).toBe("Already Typed");
    expect(val('input[name="lastName"]')).toBe("Ali Hassan");
    expect(val('input[name="email"]')).toBe("mona@example.com");
    expect(val('input[name="city"]')).toBe("Cairo");
    expect(submitted).toBe(false);
  });

  it("fills Teamtailor, and leaves fields the profile has no value for empty", () => {
    const doc = load("teamtailor");
    common.fillForm(doc, SELECTORS.teamtailor.selectors, profile);
    expect(val('input[name="candidate[first_name]"]')).toBe("Mona");
    expect(val('input[name="candidate[portfolio]"]')).toBe("https://mona.example");
    expect(val('input[name="candidate[linkedin]"]')).toBe("");
  });

  it("fills Recruitee but never overwrites what the user already typed", () => {
    const doc = load("recruitee");
    const filled = common.fillForm(doc, SELECTORS.recruitee.selectors, profile);
    expect(val('input[name="candidate[name]"]')).toBe("Already Typed");
    expect(filled).not.toContain("full_name");
    expect(val('input[name="candidate[email]"]')).toBe("mona@example.com");
    expect(val('textarea[name="candidate[cover_letter]"]')).toBe("");
  });

  it("does not invent values: an empty profile fills nothing", () => {
    const doc = load("workable");
    expect(common.fillForm(doc, SELECTORS.workable.selectors, {})).toEqual([]);
  });

  it("the manifest has a content script and host permission for each new ATS, and no broad permissions", () => {
    const manifest = JSON.parse(readFileSync(path.join(extDir, "manifest.json"), "utf8"));
    expect(manifest.manifest_version).toBe(3);
    expect(manifest.permissions).toEqual(["storage"]);
    const hosts: string[] = manifest.content_scripts.flatMap((c: { matches: string[] }) => c.matches);
    for (const h of ["apply.workable.com", "jobs.smartrecruiters.com", "teamtailor.com", "recruitee.com", "myworkdayjobs.com", "icims.com"]) {
      expect(hosts.some((x) => x.includes(h))).toBe(true);
    }
    const withCommon = manifest.content_scripts.filter((c: { js: string[] }) => c.js.includes("ats-common.js"));
    expect(withCommon.length).toBe(6);
    for (const c of withCommon) expect(c.js).toEqual(["ats-common.js", "ats-selectors.js", "content-ats.js"]);
  });
});
