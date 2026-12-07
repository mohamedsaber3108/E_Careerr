# Owner QA checklist: jobs.usamif.com after the batch-5 deploy

For the owner, in a browser. Every step is read-only or additive: no real payment, no deletion of data. Where a step
would create a record (a test sign-up, a test job posting), it says so.

Use a test account for the job seeker and the company, not a real person's. Do not press Submit on a real employer
application form unless you truly mean to apply.

## How to report a failure

Send the Lead one message per failure, with:
1. the step ID (for example `JS-6`);
2. the page address, language (EN or AR), theme (light or dark), device width;
3. the time (UTC) and a screenshot;
4. the red error text from the browser console, if any. Never paste a token, a connect code or a password.

Package tags below say who owns the area. They are the tags used in this batch; the Lead routes anything unclear.

| Area | Tag |
|---|---|
| Landing, legal pages, privacy page | P06 |
| Job page and job list | P05 |
| Apply review, extension, applications page badge, direct-apply gate, employer posting form, request limits | P04 |
| Admin console, switches, approvals, audit log | P01 |
| Scraping sources, job quality states | P03 |
| Plans, billing notice | P07 |

## 0. Server checks first (read-only)

Run on the production host from the `backend` directory, with the same environment the service uses. None of them
changes anything. If one fails, stop and report it before the browser steps.

| # | Command | A good result looks like | If not |
|---|---|---|---|
| S-1 | `python manage.py preflight_env` | One line per required name ending `OK`, then `MOCK_PROVIDER  OK` and the last line `PREFLIGHT OK`. A line ending `WEAK` is allowed: the last line then says `PREFLIGHT OK with warnings: ...`. | Any `MISSING`, or `MOCK_PROVIDER  REFUSED (...)`, ends with `PREFLIGHT FAILED: do not restart the service.` and exit code 1. Report the names only. Check `NUM_PROXIES` is there (1 behind nginx alone). |
| S-2 | `python manage.py direct_apply_gate` | `Policy for jobs without a verified link: label` (or `hide`), the counts, `Offenders (Apply shown, no verified link): 0`, last line `GATE PASSED`. | `GATE FAILED: N visible job(s) show Apply without a verified direct link.` with job ids and hosts is a release blocker. Report the lines. |
| S-3 | `python manage.py direct_apply_gate --strict` | With the policy on `hide`: `GATE PASSED` and `Visible without a verified direct link: 0`. With the default policy `label` it is EXPECTED to fail with `GATE FAILED (strict): N visible job(s) have no verified direct link.` Those jobs show without an Apply button. The release rule "100% of visible jobs have a verified link" holds only under `hide`. | Do not switch the policy for this check. Report the number N; the owner decides label or hide (Admin, Direct apply). |
| S-4 | `python manage.py pending_ai_drafts` | `AI drafts waiting for a staff decision:` with a count per type (zero is fine), `Job summaries with no approval request yet: N`, and the line ending `(switch ai_content_approval: on)`. | `OFF` on that last line means AI text can reach visitors without approval. Report it. |
| S-5 | `python manage.py private_media_plan` | Two folder lines, then `Total to move: N. DRY RUN ONLY: nothing was changed.` N is the number of private uploads still in the public folder. Zero is the goal. | A non-zero N is not a failure by itself: report N. Moving files needs your approval and a backup (see `audit/PRIVATE_MEDIA.md`). Do not move anything during this QA. |
| S-6 | `python manage.py direct_apply_report` | A table: total visible jobs, share with a verified direct link, by source. | Report the numbers; save them as the baseline (`audit/direct_apply_baseline.md`). |
| S-7 | `python manage.py sample_apply_links --n 200` (optional) | `Sampled 200 public jobs ...` and a pass rate. It makes one GET to each employer page, no POST. Target: no aggregator as final host. | Report the pass rate and any aggregator line. |

| S-8 | `python manage.py payments_readiness` (branch `ecareer/p09-payments-gating`) | First line `PAYMENTS_ENABLED is OFF`, then one line per go-live item starting `OK` or `MISSING` (names only, no values), last line `N item(s) missing`. | It exits with code 1 while payments are off, because items stay MISSING (for example the manual webhook signature test). This is expected: treat it as a report only, not a failure. Report the MISSING names. `PAYMENTS_ENABLED is ON` is not expected in batch 5: report it at once. |

Payments are also checked in the browser (section 7).

## 1. Visitor (signed out)

| ID | Action | Expected | Report to |
|---|---|---|---|
| V-1 | Open `/`. | Landing page loads, no console errors, English by default. | P06 |
| V-2 | Switch to Arabic with the language toggle. | Page text is Arabic, layout flips to right-to-left, nothing overlaps. | P06 |
| V-3 | Switch dark and light, in both languages. | Text stays readable in each, no white boxes in dark mode. | P06 |
| V-4 | Browser developer tools, device width 375 px (phone), reload `/`, scroll the whole page. | No sideways scroll, buttons tappable, menu opens, no cut-off text. Repeat in Arabic. | P06 |
| V-5 | Open `/pricing`. | Plans show. Any buy button leads to sign-in or the "payments not open" notice, never a card form that takes money. | P07 |
| V-6 | Open `/legal`, then the Privacy Policy. | Pages load in EN and AR. The privacy page has a browser-extension section saying what it reads, what it sends and how to revoke. | P06 |
| V-7 | Open a job link while signed out (for example `/jobs/<slug>`). | Redirected to sign-in, or the page opens without an Apply button. No employer address is shown. | P05 |

## 2. Job seeker

| ID | Action | Expected | Report to |
|---|---|---|---|
| JS-1 | Sign up at `/login` with a test email (creates a test account). | Account created, confirmation or onboarding screen. | P01 |
| JS-2 | Open `/app/profile` and upload a CV (PDF). | Upload succeeds, no error, parsed fields appear. | P01 |
| JS-3 | Look at the profile completeness. | A percentage and a list of what is missing; it rises after the CV upload. | P01 |
| JS-4 | Open `/app/jobs` and open a job that shows "Apply link checked on <date>". | Job page loads: facts, Apply Now button. Page text matches the job. | P05 |
| JS-5 | Press Apply Now (account has a CV, the job offers assisted apply). | The "Before you apply" review opens: your CV choice(s), optional cover letter, a note saying the extension will pre-fill, or to install it. Nothing opens yet. The cover letter button may use AI credits: skip it if you do not want that. | P04 |
| JS-6 | Press "Open the employer page". | A new tab opens the employer's own page (not LinkedIn, Indeed, Wuzzuf or Bayt). The E-Career tab stays open. | P04 |
| JS-7 | Go to `/app/applications`. | A "Did you apply?" card for that job with Yes and No buttons. | P04 |
| JS-8 | Press "Yes, I applied". | The card disappears and the job shows in the list with the badge "Clicked, not confirmed". Reload: still one entry. | P04 |
| JS-9 | Open a job that has no verified link (a job card or page that says the link is not verified yet). If the policy is `hide` there is no such job in the list: tick this step as "hidden by policy". | No Apply Now button, a clear "not verified yet" note. The page never shows an employer address. | P04 |
| JS-10 | As a visitor and as a user without a CV, press Apply on a verified job. | Visitor and no-CV user go straight to the link, no review dialog. | P04 |

## 3. Browser extension

Use Chrome or Edge. Take the folder `browser-extension` from the repository checkout, or the zip built by
`node build.mjs` (unzip it first).

| ID | Action | Expected | Report to |
|---|---|---|---|
| X-1 | `chrome://extensions` (or `edge://extensions`), turn on Developer mode, Load unpacked, choose the folder. | The extension loads with the E-Career icon, no error badge. Its permissions say only storage and access to jobs.usamif.com. | P04 |
| X-2 | Open `/app/settings` signed in. | A "Browser extension" card says Not connected. | P04 |
| X-3 | Press "Connect browser extension". | Within a few seconds the card says Connected. No token or code is shown anywhere. | P04 |
| X-4 | Click the extension icon. | The popup says Connected. | P04 |
| X-5 | Open the application form of a real job on one supported site (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Teamtailor, Recruitee, Workday or iCIMS). Do not submit. | Name, email and other profile fields are filled where your profile has them; a blue banner says the fields were pre-filled and you submit yourself; a note sits beside the CV upload. Nothing is submitted or clicked for you. Ashby and the Workday/iCIMS selectors have not been seen on a live form yet: note exactly what happened. | P04 |
| X-6 | (Only if you really apply.) Submit the form yourself. | On the "application submitted" page a green banner says the application is tracked; `/app/applications` shows it with "Confirmed on the employer site". | P04 |
| X-7 | In `/app/settings` press "Revoke access". | The card says Not connected and shows the revoked message; the popup says Not connected. | P04 |
| X-8 | Reload the application form from X-5. | Nothing is pre-filled and no banner appears. | P04 |
| X-9 | Press Connect again, then check Settings says Connected. | Works again with a new key (the old one stays revoked). | P04 |

## 4. Company (employer)

Creates a test posting. Use a test company account.

| ID | Action | Expected | Report to |
|---|---|---|---|
| C-1 | Open `/app/employer/post-job`. | The form shows "How candidates apply" with two choices: Quick apply on E-Career, and Your own application page. | P04 |
| C-2 | Choose your own page, enter a LinkedIn or Indeed address, save. Switch the site to Arabic and repeat. | A red message in the page language says job boards cannot be the application page. Nothing is saved. | P04 |
| C-3 | Enter an address on a different domain from your company's, save. | A red message says the page must be on your company's domain or ATS page. | P04 |
| C-4 | Choose Quick apply on E-Career, fill the rest, save the draft, then Submit for Review. | Saved without an address; status Pending Review. | P04 |
| C-5 | As staff, approve the posting (Django admin, Job postings, action "Approve selected job postings"). | The job is created and appears under `/app/jobs`. | P01 |
| C-6 | As the job seeker, open that job. | A Quick Apply button (apply on E-Career) and no external Apply link. Apply with your CV. | P05 |
| C-7 | As the company, open `/app/employer/applicants`. | The test applicant appears with the CV. | P01 |

## 5. Admin

Use a staff account. MFA must be on.

| ID | Action | Expected | Report to |
|---|---|---|---|
| A-1 | Sign in at `/login` as staff. | A second step asks for the authenticator code; wrong code is refused; right code signs in. | P01 |
| A-2 | Open `/admin/console`. | The console home shows tiles for the areas your role may see (for example Alerts, Issues, System health). No tile shows a red error. | P01 |
| A-3 | Open Feature switches. Look only; do not change anything. | The list loads. `native_quick_apply` and `assisted_apply` are on; checkout/payments are off. | P01 |
| A-4 | Open the "Blocked job sites" module (id `blocklist`, Arabic label "مواقع وظائف محظورة", branch `ecareer/p03-scraping`) and find the blocked domains list. | Aggregators (LinkedIn, Indeed, Wuzzuf, Bayt and others) are listed as blocked. If you cannot find the list, report where you looked. | P04 |
| A-5 | Open "Direct apply". Read only: do not press Save. | Shows the policy (label or hide), the match threshold (0.85), the fresh-check hours (0 means off), the last re-verification, the run table (checked, ok, Apply removed, errors, duration, why it ended) and the direct-apply health numbers. The numbers match S-2 and S-6. | P04 |
| A-6 | Open Approvals. Look only; do not approve or reject. | Pending AI drafts are listed with their type; the count matches S-4. | P01 |
| A-7 | Open the Audit log. | Your earlier actions from this QA appear (for example the extension connect code and exchange for your own account, the approval of the test posting) with time, who and what. No tokens or codes in the text. | P01 |
| A-8 | Open Scraping sources and System health. | Both load; no source stuck in an error state without a note. | P03 |

## 6. Limits (quick checks, signed out)

| ID | Action | Expected | Report to |
|---|---|---|---|
| L-1 | On `/login` submit a wrong password 12 times quickly with a test email. | After about 10 attempts a "too many requests" message appears and sign-in is refused for a minute. | P04 |
| L-2 | Repeat while signed in to another account in a second window. | The limit still applies (a signed-in session does not lift it). | P04 |

## 7. Payments are off

| ID | Action | Expected | Report to |
|---|---|---|---|
| P-1 | Open `/app/billing`. | The notice "Payments are not open yet" (Arabic version in AR). No pay button takes money. | P07 |
| P-2 | Open `/app/employer/billing` as the company. | Same notice or a read-only plan view. No card form. | P07 |
| P-3 | Press any upgrade or buy button you can find. | Goes to the notice, or shows a message that payments are closed. No payment page from a bank. | P07 |

## Sign-off

Copy this block into your message to the Lead when you finish:

```
Batch 5 QA, date (UTC):
Server checks S-1..S-8 (S-8 is report only): pass / fail (list)
Sections 1..7: pass / fail (list step IDs that failed)
Left as test data: test job seeker email, test company, test posting
```

## Batch 5 server steps

The deploy steps for the server are in `deploy/BATCH5_DEPLOY_STEPS.md` on branch `ecareer/p06-golive-landing`.
Follow that file for the deploy itself. This checklist only covers the checks before and after it.
