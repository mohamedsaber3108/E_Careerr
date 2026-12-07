/**
 * Spec 06 req 3.4: the extension recognises each ATS "application submitted" page from saved fixtures.
 * Detection looks at the URL path and heading text only, never at form values.
 */
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { describe, expect, it } from "vitest";

const extDir = path.resolve(__dirname, "../../../../browser-extension");
const req = createRequire(import.meta.url);
const { detectConfirmation, atsForHost } = req(path.join(extDir, "ats-confirm.js"));

function load(name: string): Document {
  document.body.innerHTML = readFileSync(path.join(extDir, "fixtures", `confirm-${name}.html`), "utf8");
  return document;
}
const at = (hostname: string, pathname = "/x/y") => ({ hostname, pathname });

const CASES: [string, string][] = [
  ["greenhouse", "boards.greenhouse.io"],
  ["lever", "jobs.lever.co"],
  ["ashby", "jobs.ashbyhq.com"],
  ["workable", "apply.workable.com"],
  ["smartrecruiters", "jobs.smartrecruiters.com"],
  ["teamtailor", "acme.teamtailor.com"],
  ["recruitee", "acme.recruitee.com"],
  ["workday", "acme.wd5.myworkdayjobs.com"],
  ["icims", "careers-acme.icims.com"],
];

describe("ATS confirmation detection (spec 06 req 3.4)", () => {
  it.each(CASES)("detects the %s confirmation page", (ats, host) => {
    const pathname = ({ ashby: "/acme/0b1c2d3e/application", workday: "/en-US/Site/job/Cairo/Eng_JR1/applicationSubmitted",
      icims: "/jobs/1234/thanks" } as Record<string, string>)[ats] ?? "/x/y";
    expect(detectConfirmation(load(ats), at(host, pathname))).toBe(ats);
  });

  it("Ashby: only on the documented application URL, and only from the success heading", () => {
    const doc = load("ashby");
    expect(detectConfirmation(doc, at("jobs.ashbyhq.com", "/acme/0b1c2d3e/application"))).toBe("ashby");
    expect(detectConfirmation(doc, at("jobs.ashbyhq.com", "/acme/0b1c2d3e/application/"))).toBe("ashby");
    for (const p of ["/acme", "/acme/0b1c2d3e", "/acme/0b1c2d3e/success", "/acme/0b1c2d3e/application/extra", "/application", "/"]) {
      expect(detectConfirmation(doc, at("jobs.ashbyhq.com", p))).toBeNull();
    }
    // no heading, no match: the URL alone proves nothing on Ashby
    document.body.innerHTML = "<h1>Apply for Backend Engineer</h1>";
    expect(detectConfirmation(document, at("jobs.ashbyhq.com", "/acme/0b1c2d3e/application"))).toBeNull();
    // the form is still on the page: not submitted yet
    document.body.innerHTML = '<h2 role="status">Your application was successfully submitted.</h2><form><input name="name"></form>';
    expect(detectConfirmation(document, at("jobs.ashbyhq.com", "/acme/0b1c2d3e/application"))).toBeNull();
  });

  it("detects by a known confirmation path even with an empty page", () => {
    document.body.innerHTML = "";
    expect(detectConfirmation(document, at("jobs.lever.co", "/acme/123/thanks"))).toBe("lever");
    expect(detectConfirmation(document, at("boards.greenhouse.io", "/acme/jobs/1/confirmation"))).toBe("greenhouse");
  });

  it("Workday and iCIMS: a 'Thank you' heading on any other page is not a confirmation", () => {
    for (const [host, ok] of [["acme.wd5.myworkdayjobs.com", "/en-US/Site/job/Cairo/Eng_JR1/applicationSubmitted"],
      ["careers-acme.icims.com", "/jobs/1234/thanks"]] as const) {
      const doc = load(host.includes("icims") ? "icims" : "workday");
      expect(detectConfirmation(doc, at(host, ok))).not.toBeNull();
      for (const p of ["/x/y", "/jobs/alerts", "/account/created", "/"]) expect(detectConfirmation(doc, at(host, p))).toBeNull();
    }
    document.body.innerHTML = "<h1>Thank you for signing up for job alerts</h1>";
    expect(detectConfirmation(document, at("acme.wd5.myworkdayjobs.com", "/en-US/Site/alerts"))).toBeNull();
    expect(detectConfirmation(document, at("careers-acme.icims.com", "/jobs/alerts"))).toBeNull();
  });

  it("ignores an unrelated host and lookalike hosts", () => {
    expect(detectConfirmation(load("greenhouse"), at("example.com"))).toBeNull();
    expect(atsForHost("boards.greenhouse.io.evil.io")).toBeNull();
    expect(atsForHost("evilicims.org")).toBeNull();
  });

  it("does not fire on an application page that is still a form", () => {
    expect(detectConfirmation(load("still-form"), at("boards.greenhouse.io"))).toBeNull();
    document.body.innerHTML = '<h1>Apply for Backend Engineer</h1><form><input name="a"></form>';
    expect(detectConfirmation(document, at("boards.greenhouse.io"))).toBeNull();
  });

  it("never reads form values: the detector source has no value, FormData or input-text access", () => {
    const src = readFileSync(path.join(extDir, "ats-confirm.js"), "utf8");
    expect(src).not.toMatch(/\.value\b|FormData|innerText|input\.|textarea\.value/);
    const sender = readFileSync(path.join(extDir, "content-confirm.js"), "utf8");
    expect(sender).toContain('sendMessage({ type: "ecareer:confirm" })');
    expect(readFileSync(path.join(extDir, "background.js"), "utf8")).toContain("JSON.stringify({ host, path })");
    expect(sender).not.toMatch(/\.value\b|FormData|\.click\(|\.submit\(/);
  });

  it("the manifest loads the detector on all nine ATS hosts", () => {
    const manifest = JSON.parse(readFileSync(path.join(extDir, "manifest.json"), "utf8"));
    const cs = manifest.content_scripts.find((c: { js: string[] }) => c.js.includes("content-confirm.js"));
    expect(cs.js).toEqual(["ats-confirm.js", "content-confirm.js"]);
    expect(cs.matches).toContain("https://jobs.ashbyhq.com/*/*/application"); // Ashby: its documented application URL only
    expect(cs.matches).not.toContain("https://jobs.ashbyhq.com/*");
    for (const h of ["greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com",
      "teamtailor.com", "recruitee.com", "myworkdayjobs.com", "icims.com"]) {
      expect(cs.matches.some((m: string) => m.includes(h))).toBe(true);
    }
    expect(manifest.permissions).toEqual(["storage"]);
  });

  it("marks the E-Career site only on the production origin", () => {
    const site = manifest0().content_scripts.find((c: { js: string[] }) => c.js.includes("content-site.js"));
    expect(site.matches).toEqual(["https://jobs.usamif.com/*"]);
    delete document.documentElement.dataset.ecareerExtension;
    const src = readFileSync(path.join(extDir, "content-site.js"), "utf8");
    new Function("location", "document", src)({ origin: "https://evil.example" }, document);
    expect(document.documentElement.dataset.ecareerExtension).toBeUndefined();
    new Function("location", "document", src)({ origin: "https://jobs.usamif.com" }, document);
    expect(document.documentElement.dataset.ecareerExtension).toBe("1");
  });
});

function manifest0() {
  return JSON.parse(readFileSync(path.join(extDir, "manifest.json"), "utf8"));
}
