# Privacy text review (AUDIT 12.14)

Compared the public legal texts (seeded by `backend/apps/legal/management/commands/seed_legal.py`, English and Arabic) and the
in-app text of the Privacy Center against the real data stores in `backend/apps/accounts/gdpr_data.py`, the retention code,
and the integrations in code. Test: `backend/apps/legal/tests/test_privacy_text_matches_registry.py` (every registry category must
be covered by the text, retention numbers and sub-processors must match the code), and
`frontend/src/pages/__tests__/PrivacyCenterText.test.tsx`.

## Mismatches found and fixed (facts only, no legal promises)

| # | Where | Mismatch | Fix |
|---|---|---|---|
| 1 | Privacy policy, "What we collect" | Did not name Rasheed chats and memory, cover letters, saved jobs and alerts, notifications, the email log, GitHub connection, extension tokens, IP address, user agent and session id on events and consent records, or the contact form | Added each, EN and AR |
| 2 | Privacy policy, "Retention" | Said only "see the matrix". The code has a 30-day export file rule, a 30-day deletion grace, and a switched-off sweep (365 days apply clicks, events, contact messages; 90 days export records) | States each as a fact, including that the sweep is **not switched on yet** |
| 3 | Your Data Rights, "Delete" | Did not say what deletion removes or keeps | Lists deleted, anonymised and kept data, and contact messages by email |
| 4 | Sub-processors and Payment Security | Called **Stripe** "our live, hosted payment checkout". Payments are switched off and the gateway in code is Mastercard MPGS hosted checkout with Alex Bank | Rewritten: payments are off, MPGS with Alex Bank is being prepared, Alex Bank direct provider not live. Stripe removed from the texts and from the seeded processor register |
| 5 | Sub-processors | No email provider listed although the platform sends mail through SMTP | Added "Email provider" (name not stated: see owner item) and a register row |
| 6 | Sub-processors | "Sentry — backend error tracking" read as active. No DSN is configured and the provider is not chosen (GlitchTip planned) | Reworded: supported when the operator configures it, none receives data today |
| 7 | Sub-processors and AI disclosure | Mentioned "Transcribe/Polly" only loosely | Names Amazon Bedrock, Amazon Transcribe and Amazon Polly and what each does |
| 8 | Privacy Center (in-app) | Export and deletion cards said nothing about contents, the 30-day file life or what is kept | Added factual descriptions, EN and AR |

## Browser extension section (added)

`/legal/privacy` (EN and AR) now has a "Browser extension (E-Career Autofill)" section written from the data-use disclosure in
`browser-extension/STORE_LISTING.md` on `ecareer/p04-direct-apply`:
- What it reads: profile fields from jobs.usamif.com; on employer sites only the page address and the headings of the confirmation page.
- What it fills, and that it never submits, clicks, answers, uploads or touches login, captcha or consent boxes.
- What it sends: access key, one-time connect code and the employer site's host name, to jobs.usamif.com only.
- What it stores: the access key in local extension storage (E-Career keeps a hash).
- No sale or sharing, and how to revoke.

The store listing says the extension sends the **host name only** (`background.js` posts `{ host }`), not a click id. The page
therefore says E-Career matches the host to the job the user pressed Apply on, and does not claim a click id is sent. The store
listing requires the policy page to carry this section before submission: it does once the new privacy version is activated (see
the note below).

Correct and left alone: no card data stored; no third-party analytics or ad trackers; talent pool is opt-in; AI does not make
hiring decisions; interview audio is deleted after transcription (`interviews/voice_service.py`).

## Important: the live database does not change by itself

`seed_legal` skips a document that already has a version ("Skip (already versioned)"). The corrected texts reach a live site only
when an admin creates a new version of each changed document (privacy, data-rights, subprocessors, payment-security,
ai-disclosure; EN and AR) in the Legal admin and activates it. The processor register is also `get_or_create`: existing rows
(including a "Stripe, Inc." row) stay until an admin edits or removes them.

## Owner items (need a lawyer or the owner, not fixed here)

1. Controller identity and privacy contact (`REQUIRES LEGAL REVIEW` in section 1).
2. Legal bases and the exact rights wording per jurisdiction (Egypt PDPL, Saudi PDPL); response time promised to users.
3. Retention periods that are legal questions: interview transcripts, consent records, audit log, orders and invoices (statutory period), contact messages and the support mailbox copy.
4. International transfers: safeguards for AWS regions, the email provider, the payment gateway; Egypt PDPC authorisation.
5. Minimum age / guardian consent (section 8).
6. Name of the email provider (SMTP host is in the live server environment, which was not inspected) and signed DPAs for every sub-processor (`dpa_signed` is NULL for all).
7. Whether the privacy texts may drop the "Status: DRAFT" banner, and approval of the Arabic text (machine translation, not reviewed).
8. Confirm the payment gateway entity and region once the bank contract exists.
