/**
 * E-Career Autofill: shared field-mapping module (spec 06 task 5).
 *
 * Used by content-ats.js (browser) and by the fixture tests (Node). Rules:
 *  - never click, submit or dispatch a submit event; the user submits;
 *  - never overwrite a field that already has a value;
 *  - only fill values the E-Career profile really has (no invented phone, no defaults).
 */
(function (root) {
  "use strict";

  function splitName(profile) {
    const first = (profile.first_name || "").trim();
    const last = (profile.last_name || "").trim();
    if (first || last) return { first, last };
    const parts = (profile.name || "").trim().split(/\s+/).filter(Boolean);
    return { first: parts[0] || "", last: parts.slice(1).join(" ") };
  }

  /** Profile (API shape) -> values by canonical field key. Empty values are left out. */
  function buildMapping(profile) {
    const { first, last } = splitName(profile || {});
    const full = [first, last].filter(Boolean).join(" ") || (profile.name || "").trim();
    const raw = {
      first_name: first,
      last_name: last,
      full_name: full,
      email: (profile.email || "").trim(),
      current_company: (profile.current_company || "").trim(),
      current_title: (profile.current_role || "").trim(),
      location: (profile.location || "").trim(),
      portfolio: (profile.portfolio_url || "").trim(),
      phone: (profile.phone || "").trim(),
      linkedin: (profile.linkedin_url || "").trim(),
    };
    const out = {};
    for (const [k, v] of Object.entries(raw)) if (v) out[k] = v;
    return out;
  }

  function findField(doc, selectors) {
    for (const sel of selectors || []) {
      let el = null;
      try {
        el = doc.querySelector(sel);
      } catch (e) {
        el = null;
      }
      const never = ["hidden", "file", "password", "checkbox", "radio", "submit", "button"];
      const inCaptcha = el && el.closest && el.closest(".g-recaptcha, [data-sitekey], [class*='captcha' i]");
      if (el && !el.disabled && !el.readOnly && !never.includes(el.type) && !inCaptcha) {
        return el;
      }
    }
    return null;
  }

  /**
   * The CV file input cannot be filled by a script (the browser forbids it) and must not be. Put a visible hint
   * next to it so the user attaches their CV themselves. Never touches the input or its value.
   */
  function hintResume(doc, selectors, text) {
    for (const sel of selectors || []) {
      let el = null;
      try {
        el = doc.querySelector(sel);
      } catch (e) {
        el = null;
      }
      if (el && el.type === "file" && !el.disabled) {
        if (el.parentNode && !el.parentNode.querySelector("[data-ecareer-hint]")) {
          const hint = doc.createElement("div");
          hint.setAttribute("data-ecareer-hint", "resume");
          hint.setAttribute("role", "note");
          hint.style.cssText = "font:13px system-ui;color:#1d4ed8;margin-top:4px;";
          hint.textContent = text || "E-Career: attach your CV here yourself.";
          el.insertAdjacentElement("afterend", hint);
        }
        return true;
      }
    }
    return false;
  }

  function setValue(el, value) {
    const proto = el.tagName === "TEXTAREA" ? el.ownerDocument.defaultView.HTMLTextAreaElement.prototype
      : el.ownerDocument.defaultView.HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
    setter.call(el, value);
    el.dispatchEvent(new el.ownerDocument.defaultView.Event("input", { bubbles: true }));
    el.dispatchEvent(new el.ownerDocument.defaultView.Event("change", { bubbles: true }));
  }

  /**
   * Fill one form. `selectors` maps a canonical key to a list of CSS selectors, tried in order.
   * Returns the list of keys that were filled.
   */
  function fillForm(doc, selectors, profile, hintText) {
    const mapping = buildMapping(profile);
    const filled = [];
    const used = new Set();
    for (const [key, value] of Object.entries(mapping)) {
      const el = findField(doc, selectors[key]);
      if (!el || used.has(el) || (el.value || "").trim() !== "") continue;
      setValue(el, value);
      used.add(el);
      filled.push(key);
    }
    hintResume(doc, selectors.resume, hintText);
    return filled;
  }

  const api = { splitName, buildMapping, findField, setValue, fillForm, hintResume };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  root.EcareerAts = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
