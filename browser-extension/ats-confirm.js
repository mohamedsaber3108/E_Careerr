/**
 * E-Career Autofill: ATS "application submitted" page detection (spec 06 req 3.4).
 *
 * The user submits the form themselves. When the ATS then shows its confirmation page, the extension tells
 * E-Career the page host so the application is tracked as confirmed. Detection reads only the URL path and the
 * text of headings and status regions. It never reads form fields, values, files or answers.
 */
(function (root) {
  "use strict";

  const THANKS = /(thank\s*you\s*(for|!)|application\s+(has\s+been\s+|was\s+)?(successfully\s+)?(submitted|received|sent)|successfully\s+submitted)/i;

  // hosts: exact host, or ".suffix" for any subdomain. path: URL path that only the confirmation page uses.
  const CONFIRM = {
    greenhouse: { hosts: ["boards.greenhouse.io", "job-boards.greenhouse.io"], path: /\/confirmation\/?$/i },
    lever: { hosts: ["jobs.lever.co"], path: /\/thanks\/?$/i },
    // Ashby shows its success message on the application URL itself (jobs.ashbyhq.com/<org>/<job-id>/application),
    // so only heading text counts, and only on that URL form. No path of its own is assumed.
    ashby: { hosts: ["jobs.ashbyhq.com"], path: null, scope: /^\/[^/]+\/[^/]+\/application\/?$/i },
    workable: { hosts: ["apply.workable.com"], path: /\/(thanks|success)\/?$/i },
    smartrecruiters: { hosts: ["jobs.smartrecruiters.com"], path: /\/(thank-you|confirmation)\/?$/i },
    teamtailor: { hosts: [".teamtailor.com"], path: /\/(thank-you|thanks)\/?$/i },
    recruitee: { hosts: [".recruitee.com"], path: /\/(thank-you|thanks|success)\/?$/i },
    // Workday and iCIMS run the detector on every page of the tenant, so a heading alone ("Thank you for...")
    // proves nothing there: only the confirmation path counts (headingOnly: false).
    workday: { hosts: [".myworkdayjobs.com"], path: /\/(applicationsubmitted|submitted)\/?$/i, headingOnly: false },
    icims: { hosts: [".icims.com"], path: /\/(thanks|thankyou|submitted)\/?$/i, headingOnly: false },
  };

  function atsForHost(hostname) {
    const host = String(hostname || "").toLowerCase();
    for (const [name, cfg] of Object.entries(CONFIRM)) {
      for (const h of cfg.hosts) {
        if (h.startsWith(".") ? host.endsWith(h) : host === h) return name;
      }
    }
    return null;
  }

  /** Text of headings and status regions only (never inputs, textareas or form values). */
  function headingText(doc) {
    const nodes = doc.querySelectorAll("h1, h2, h3, [role='status'], [role='alert'], [data-automation-id*='ubmitted']");
    return Array.from(nodes).map((n) => n.textContent || "").join(" \n ").slice(0, 2000);
  }

  /**
   * Returns the ATS name when `doc` at `location` is that ATS's "application submitted" page, else null.
   * A page counts when its path is a known confirmation path, or (not on Workday or iCIMS) a heading/status says
   * it was submitted while no editable application field is left on the page.
   */
  function detectConfirmation(doc, loc) {
    const ats = atsForHost(loc.hostname);
    if (!ats) return null;
    const cfg = CONFIRM[ats];
    if (cfg.scope && !cfg.scope.test(loc.pathname || "")) return null;
    if (cfg.path && cfg.path.test(loc.pathname || "")) return ats;
    if (cfg.headingOnly === false || !THANKS.test(headingText(doc))) return null;
    const stillForm = doc.querySelector("form input:not([type=hidden]):not([type=submit]):not([type=button]), form textarea");
    return stillForm ? null : ats;
  }

  const api = { CONFIRM, THANKS, atsForHost, detectConfirmation };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.EcareerAtsConfirm = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
