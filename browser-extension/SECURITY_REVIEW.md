# Browser extension security review

Scope: `browser-extension/` at the commit that adds this file. Tests that keep each result true:
`frontend/src/extension/__tests__/extensionSecurity.test.ts` (and the fixture tests beside it). Results come from reading the code and running those tests. Nothing here was checked in a real browser or in the Chrome Web Store review.

## Change made by this review
The content scripts used to read the token from `chrome.storage.local` and call the API from the ATS page. Content-script requests follow the page's CORS rules, and the token sat in code running on third-party pages. The token and every API call now live in the service worker `background.js`. Content scripts send it `{type: "ecareer:profile"}` or `{type: "ecareer:confirm"}` and get back the profile (or "ok"). The token never reaches a page-side script.

## Checks

| # | Check | Result | How it is kept true |
|---|-------|--------|---------------------|
| 1a | Permissions minimal | Pass. `permissions` is `["storage"]` only. `activeTab` was declared and never used, so it was removed. No tabs, history, cookies, webRequest, scripting, nativeMessaging, declarativeNetRequest. | test "only the storage permission" |
| 1b | Host permissions | Pass. Only `https://jobs.usamif.com/*` (the API). The ATS hosts were listed as host permissions with `/*`; they are not needed for content scripts and were removed. No `<all_urls>`, no `http://`, no `*://`. | test "host permissions are the E-Career API origin only" |
| 1c | Content script matches narrow | Pass. Nine form-filling scripts match only application pages (Greenhouse `/*/jobs/*`, Lever `/*/*/apply`, Ashby `/application*`, Workable `/*/j/*`, SmartRecruiters, Teamtailor `/jobs/*`, Workday `/job/*` and `/apply*`, iCIMS `/jobs/*`, Recruitee `/o/*`). The confirmation detector matches each ATS host wide, because the "submitted" page has its own URL, but it reads only the URL path and heading text and sends only the host. | tests "every content script match is https...", "form-filling scripts run only on application form pages" |
| 1d | MV3 CSP | Pass. `extension_pages`: `script-src 'self'; object-src 'self'; base-uri 'none'; connect-src https://jobs.usamif.com`. No `unsafe-eval`, no `unsafe-inline`, no remote script. No `web_accessible_resources`, no `externally_connectable`. | test "extension-pages CSP" |
| 2a | Token storage | Pass. Kept in `chrome.storage.local` (extension-private), never in page `localStorage`, cookies or the DOM. Read only by `background.js` and `popup.js`. | tests "only background.js and the popup read the token", "no localStorage or document.cookie" |
| 2b | Token scope and revocation | Pass, server side. Tokens carry scopes (`profile_read`, `jobs_read`, `autofill_log`), expire after 90 days, can be revoked on the site (`/auth/extension-tokens/<id>/revoke/`). On a 401 or 403 the worker deletes the stored token. Only the hash is stored on the server. | `apps/accounts/tests/test_extension_tokens.py`; worker test "forgets the token" |
| 2c | Token sent only to the E-Career API | Pass. The only fetch target is `https://jobs.usamif.com/api/v1`, requests use `credentials: "omit"`, and the token appears only in the `Authorization` header. | test "the token is kept in chrome.storage.local, and the API origin is the only fetch target" |
| 3a | No profile data outside matched apply forms | Pass. Fill scripts run only on the application-page patterns in 1c. `fillForm` fills text-like fields only, skips fields that already have a value, hidden, file, password, checkbox, radio, submit and button inputs, and anything inside a captcha container. | `atsApplyForms.test.ts`, `atsFixtures.test.ts` |
| 3b | Message handlers check the sender | Pass. The worker acts only when `sender.id` is this extension, a tab is present, and `sender.url` is https on a supported ATS host. It accepts two fixed message types. The confirm host is taken from the sender's URL, never from the message. No `onMessageExternal`, no `window.postMessage`, no window `message` listener anywhere. | worker tests "ignores another extension / non-ATS / http / look-alike / no tab / unknown type", "confirm sends the sender's own host" |
| 4 | No remote code, eval or HTML injection | Pass. No `eval`, `new Function`, string timers, `innerHTML`, `insertAdjacentHTML`, `document.write`, remote `importScripts` or script tags in any extension file. Banners and hints use `textContent`. `popup.html` has no inline script or handler. | tests per script file, "popup.html loads only its own script" |
| 5 | Site handshake | Pass. `content-site.js` runs only on `https://jobs.usamif.com/*`, re-checks `location.origin` and sets one attribute (`data-ecareer-extension="1"`). It sends and receives no message and touches no token or profile. No dev origin is allowed in this build; a local build that needs one must add it to its own copy of the manifest and this script. | test "marks the E-Career site only on the production origin" |
| 6 | Never submits or auto-confirms | Pass. No `submit()`, `click()`, `requestSubmit` or submit events in any script; the user submits. | test "no auto-submit code in the content scripts"; fixture tests assert no submit or click fired |

## Left open
- **Live-browser verification:** the checks run against saved fixtures and a fake `chrome` API. Install the unpacked extension and run `MANUAL_QA_TEST_PLAN.md` (T4 to T7) on a live posting of each ATS before publishing.
- **Pasted token:** the user still pastes the token into the popup (a password field). A one-click connect from the site would need a signed handshake and is not built.
- **API CORS:** content scripts no longer call the API, so the API does not need to allow ATS origins. The popup and worker call it from the extension origin, which `host_permissions` covers.
- **Chrome Web Store:** the store listing needs a stated purpose for the host permission and a privacy policy page. Owner input.
