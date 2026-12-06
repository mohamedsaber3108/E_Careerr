/**
 * Per-ATS selectors (spec 06 task 5). Each list is tried in order; the first usable field wins.
 * Named fields come first, then standard `autocomplete` hints that every well-built form carries.
 * Verified against the saved HTML fixtures in browser-extension/fixtures/. They still need a manual check on a
 * live posting of each ATS (see MANUAL_QA_TEST_PLAN.md) because the vendors change their markup.
 */
(function (root) {
  "use strict";

  const common = {
    first_name: ['input[autocomplete="given-name"]'],
    last_name: ['input[autocomplete="family-name"]'],
    email: ['input[type="email"]', 'input[autocomplete="email"]'],
  };

  const SELECTORS = {
    workable: {
      hosts: ["apply.workable.com"],
      selectors: {
        first_name: ['input[name="firstname"]', '[data-ui="firstname"]', ...common.first_name],
        last_name: ['input[name="lastname"]', '[data-ui="lastname"]', ...common.last_name],
        email: ['input[name="email"]', '[data-ui="email"]', ...common.email],
        location: ['input[name="address"]', '[data-ui="address"]'],
        current_title: ['input[name="headline"]', '[data-ui="headline"]'],
        portfolio: ['input[name="website"]'],
        phone: ['input[name="phone"]', '[data-ui="phone"]', 'input[type="tel"]', 'input[autocomplete="tel"]'],
        linkedin: ['input[name="linkedin"]', '[data-ui="linkedin"]'],
        resume: ['input[type="file"][name="resume"]', 'input[type="file"][data-ui="resume"]', 'input[type="file"]'],
      },
    },
    smartrecruiters: {
      hosts: ["jobs.smartrecruiters.com"],
      selectors: {
        first_name: ['input[name="firstName"]', 'input[id*="firstName"]', ...common.first_name],
        last_name: ['input[name="lastName"]', 'input[id*="lastName"]', ...common.last_name],
        email: ['input[name="email"]', ...common.email],
        location: ['input[name="city"]', 'input[id*="city"]'],
        portfolio: ['input[name="website"]'],
        phone: ['input[name="phoneNumber"]', 'input[name="phone"]', 'input[type="tel"]', 'input[autocomplete="tel"]'],
        linkedin: ['input[name="linkedInUrl"]', 'input[id*="linkedin" i]'],
        resume: ['input[type="file"][name="resume"]', 'input[type="file"]'],
      },
    },
    workday: {
      hosts: [".myworkdayjobs.com"],
      selectors: {
        first_name: ['input[data-automation-id="legalNameSection_firstName"]', 'input[name="firstName"]', ...common.first_name],
        last_name: ['input[data-automation-id="legalNameSection_lastName"]', 'input[name="lastName"]', ...common.last_name],
        email: ['input[data-automation-id="email"]', ...common.email],
        location: ['input[data-automation-id="addressSection_city"]'],
      },
    },
    icims: {
      hosts: [".icims.com"],
      selectors: {
        first_name: ['input[name="firstName"]', 'input[id*="FirstName"]', ...common.first_name],
        last_name: ['input[name="lastName"]', 'input[id*="LastName"]', ...common.last_name],
        email: ['input[name="email"]', 'input[id*="Email"]', ...common.email],
        location: ['input[name="city"]', 'input[id*="City"]'],
      },
    },
    teamtailor: {
      hosts: [".teamtailor.com"],
      selectors: {
        first_name: ['input[name="candidate[first_name]"]', ...common.first_name],
        last_name: ['input[name="candidate[last_name]"]', ...common.last_name],
        email: ['input[name="candidate[email]"]', ...common.email],
        linkedin: ['input[name="candidate[linkedin]"]'],
        portfolio: ['input[name="candidate[portfolio]"]'],
        phone: ['input[name="candidate[phone]"]', 'input[type="tel"]', 'input[autocomplete="tel"]'],
        resume: ['input[type="file"][name="candidate[resume]"]', 'input[type="file"]'],
      },
    },
    recruitee: {
      hosts: [".recruitee.com"],
      selectors: {
        full_name: ['input[name="candidate[name]"]', 'input[name="name"]', 'input[autocomplete="name"]'],
        email: ['input[name="candidate[email]"]', 'input[name="email"]', ...common.email],
        location: ['input[name="candidate[city]"]', 'input[name="city"]'],
        portfolio: ['input[name="candidate[website]"]'],
      },
    },
  };

  /** Which ATS a hostname belongs to, or null. A host entry starting with "." matches any subdomain. */
  function detectAts(hostname) {
    const host = String(hostname || "").toLowerCase();
    for (const [name, cfg] of Object.entries(SELECTORS)) {
      for (const h of cfg.hosts) {
        if (h.startsWith(".") ? host.endsWith(h) : host === h) return name;
      }
    }
    return null;
  }

  const api = { SELECTORS, detectAts };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.EcareerAtsSelectors = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
