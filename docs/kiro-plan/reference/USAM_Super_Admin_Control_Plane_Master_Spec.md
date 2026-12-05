# USAM — Unified Super Admin & Product Control Plane

**Master Vision, Product Requirements, Architecture Guardrails & Implementation Brief**  
**Version:** 1.0  
**Prepared:** 18 November 2026  
**Scope:** USAM shared ecosystem + Education + Career + Freelancing + Kids + Communities (where the product/module exists)  
**Status:** Product/engineering specification — implementation must begin with repository and live-product discovery.

---

## 0. The instruction to the engineering / AI implementation team

You are working on the USAM ecosystem. Your task is to design and implement a **secure, integrated, exceptionally usable Super Admin Control Plane** that gives authorized USAM operators comprehensive control over every supported product capability, its content, users, commercial activity, analytics, automations, integrations, and technical health.

This document is the master specification. Read it completely before changing code. Do not implement only the visible dashboard shell, a static mock, or a generic template. The result must be connected to real product data and real operations through the safest compatible integration layer.

### Mandatory operating rules

1. **Inspect before modifying.** Start by inspecting every supplied repository, deployment configuration, database schema, existing API, authentication flow, frontend routes, background workers, payment integration, current analytics, and the live public product pages. Build a factual inventory of what exists, what works, what is partially implemented, what is missing, and what cannot be verified.
2. **Inspect every applicable product.** The public USAM website currently presents four main destinations: Education, Career, Freelancing, and Kids. Inspect all products that are available in the supplied environment. Inspect Communities too if its code/product is present. Do not assume that the public landing page reveals every authenticated feature. Use authorized test/admin credentials supplied by the owner. If credentials or access are unavailable, finish all read-only inspection possible, document the exact blocker, and request access rather than pretending to have inspected protected pages.
3. **Do not guess product behavior.** Do not invent existing features, data fields, routes, roles, payment states, APIs, or business rules. Infer only where clearly supported by the code or product. Mark assumptions and ask the owner only when a consequential business decision cannot be safely inferred.
4. **Preserve existing product identity.** The admin UI must feel like a native extension of the relevant USAM product. Reuse the actual logo, color tokens, gradients, typography, motion language, card styles, borders, shadows, and interaction patterns from the product itself. Do not invent a disconnected “generic SaaS admin template”.
5. **Preserve existing product behavior.** Do not break or casually rewrite current frontend flows, APIs, backend services, payment contracts, authentication, user data, or production URLs. Prefer adapters, explicit contracts, additive schema migrations, and backward-compatible changes. Any necessary change to an existing API/backend/frontend must be minimal, documented, tested, and justified.
6. **No manual operational workarounds after delivery.** A privileged operator should not need direct database edits, server commands, code edits, or developer intervention for routine content, user, plan, coupon, campaign, scraping, and product configuration tasks. Those operations must be exposed through secure admin workflows. Engineering changes are still required to build the system; “no intervention” means normal administration must happen in the dashboard, not by manually editing production code or the database.
7. **AI proposes; policy governs.** AI may analyze, draft, generate, classify, recommend, and prepare actions. It must not silently perform irreversible, financial, security-sensitive, privacy-sensitive, or high-impact actions. Use previews, permission checks, policy limits, confirmation, and approval workflows.
8. **Use open-source repositories as research candidates, not mandatory dependencies.** Inspect repository activity, maintainers, license, security posture, compatibility, deployment cost, data handling, and maintenance burden before adopting anything. Do not clone a whole product merely because a repository looks impressive.
9. **Every feature needs a real data contract and acceptance test.** No non-functional buttons, fake numbers, mock analytics in production, or UI controls that are not wired to backend behavior.
10. **Deliver incrementally and prove it works.** Provide an audit report, architecture proposal, implementation plan, working increments, migrations, tests, deployment/rollback notes, and a final gap report.

### Critical clarification about the existing stack

A fully functional control plane cannot securely control a product without communicating with that product’s backend or its trusted data layer. Therefore, this specification does **not** authorize uncontrolled rewriting of existing APIs or product code. It requires the smallest safe integration surface needed to support administration: authenticated admin endpoints, internal service adapters, event/webhook consumers, read models, and carefully scoped write operations. Preserve existing public API contracts unless a documented, tested change is necessary.

---

## 1. What USAM is building

USAM is a connected ecosystem for learning, career development, independent work, and children’s discovery. The public USAM site describes four product destinations:

- **USAM Education:** courses, practice, simulations, learning paths, and certificates.
- **USAM Career:** jobs, career direction/graph, CV preparation, interview practice, and salary-related guidance; with separate candidate and company experiences where implemented.
- **USAM Freelancing:** talent, services, solutions, teams, and experts; connecting people who offer expertise with people or organizations that need outcomes.
- **USAM Kids:** missions, coding, English, projects, characters, and a parent/child experience for ages 7–15 as publicly described.
- **Communities:** include as a product/module only where an actual community feature or codebase exists; support community-level management and moderation where applicable.

The ecosystem should be manageable through one coherent Super Admin system while each product keeps its own purpose, business logic, experience, and product-specific modules.

### The intended result

One secure administrative system with:

- A common Super Admin foundation across products.
- Product-specific admin workspaces that understand each product’s actual entities and workflows.
- A common identity, permission, audit, notification, analytics, and integration layer where technically and legally appropriate.
- Product-aware financial attribution and one coherent payment/billing operations view.
- Embedded AI chats and specialized agents with real, permission-scoped tools.
- Reliable observability, testing, bug reporting, security monitoring, and alerting.
- A strong, fast, responsive UI consistent with USAM’s product design system.
- Arabic and English, full RTL/LTR support, and dark/light modes.

### One ecosystem does not mean one undifferentiated product

Do not merge Education, Career, Freelancing, Kids, and Communities into a single feature set. The common layer should be shared, while each product’s admin workspace should expose only relevant modules. A capability that does not exist in a specific project must not be forced into it. Conversely, if the project contains an existing feature not explicitly named in this document, inventory it and make it administrable where appropriate.

---

## 2. First phase: mandatory product and codebase discovery

Before implementation, create a **USAM Product & Technical Inventory**. This is a required deliverable, not an optional preliminary step.

### 2.1 Inspect the public ecosystem and every product

Start with the official domain and the links currently listed by the USAM site. Publicly discoverable entry points include:

- USAM main site: <https://usamif.com/>
- Ecosystem overview: <https://usamif.com/ecosystem>
- Product guide: <https://usamif.com/guide>
- About: <https://usamif.com/about>
- Pricing: <https://usamif.com/pricing>
- Payments information: <https://usamif.com/payments>
- Trust center: <https://usamif.com/trust>
- Education destination currently listed in the payment directory: <https://edu.usamif.com/>
- Career destination currently listed in the payment directory: <https://jobs.usamif.com/>
- Freelancing destination currently listed in the payment directory: <https://freelancing-platform.usamif.com/>
- Kids destination currently listed in the payment directory: <https://kids.usamif.com/>

**Canonical-domain verification is required.** The public search index has also exposed an Education entry point at `education.usamif.com`, while the current payment directory lists `edu.usamif.com`. Verify DNS, redirects, deployment configuration, and the actual canonical production URL before hard-coding any domain. The same applies to any product whose live domain differs from the directory.

The public pages describe product-level accounts, pricing, and service conditions as being managed by each destination. Do not assume cross-product single sign-on, account merging, unified entitlements, or shared billing already exist. Discover the actual implementation first.

**Inspection limitation for this specification:** the public USAM pages were reviewable, but the product applications are JavaScript-driven and/or did not expose their authenticated interiors to the public inspection pass. No private product login was performed because no credentials were supplied in this task. Therefore, the requirements below are a comprehensive implementation brief grounded in the public product descriptions and the owner’s requirements; the receiving engineering agent must complete the authenticated, route-by-route product inspection in Phase 0 before claiming that every existing in-product feature has been audited.

### 2.2 For each product, inspect the full experience

Use browser-driven inspection and authorized credentials where available. Inspect desktop and mobile layouts, Arabic and English, logged-out and logged-in experiences, all user roles, all navigation items, all settings, and the complete purchase or conversion journey.

Capture:

- All public routes and landing-page sections.
- Every authenticated route and feature.
- Signup, login, password recovery, verification, onboarding, and profile flows.
- User dashboards and every role-specific dashboard (e.g. learner/candidate/company/client/freelancer/parent/child/community moderator).
- Content and data objects that users can create, edit, publish, save, purchase, or delete.
- All buttons, forms, filters, sorting, search, pagination, imports, exports, and upload flows.
- Pricing, subscriptions, checkout, payment gateway redirects, receipts, billing history, renewals, cancellations, and refunds where present.
- AI features, prompts, agents, generated artifacts, token/cost behavior, and feedback loops.
- Notifications, emails, and scheduled actions.
- Third-party integrations and external links.
- Responsive behavior, loading states, error states, empty states, and 404/5xx behavior.
- Current design tokens, animations, and reusable components.

For each capability, record its route, owner product, data source, API/backend endpoint, permissions, status, dependencies, and whether an admin action is required.

### 2.3 Codebase and infrastructure audit

Inspect the actual stack; do not assume React, Next.js, Node, Python, PostgreSQL, or any particular framework. Inspect:

- Repository structure, branch, commit, package manager, runtime, build scripts, and deployment method.
- Frontend route map, component system, themes, localization, and current UI dependencies.
- Backend services, API routes, authentication middleware, authorization rules, background jobs, schedulers, queues, and webhooks.
- Database engine, schema, migrations, constraints, indexes, relationships, soft deletion, backups, and retention.
- Object/file storage, media handling, uploads, signed URLs, and CDN behavior.
- Payment gateways, webhook verification, subscriptions, transaction records, and reconciliation.
- Email/SMS/push providers and notification templates.
- Existing logs, metrics, error tracking, analytics, and uptime checks.
- Current hosting, domains, TLS, DNS, reverse proxy, firewall/WAF, secrets, CI/CD, and staging/production separation.
- Existing vulnerabilities, outdated packages, secrets exposure, access-control gaps, and failed/disabled tests.

### 2.4 Discovery deliverables

Create and maintain these documents inside the project (or a clearly agreed documentation location):

1. `PRODUCT_INVENTORY.md` — route-by-route and feature-by-feature product inventory.
2. `CURRENT_ARCHITECTURE.md` — actual frontend/backend/database/infrastructure architecture and data flows.
3. `ADMIN_CAPABILITY_MATRIX.md` — which existing capability needs which admin control, by product.
4. `INTEGRATION_GAP_REPORT.md` — missing APIs/events/permissions/data required to make administration real.
5. `RISK_AND_SECURITY_AUDIT.md` — findings, severity, impact, and recommended mitigations.
6. `IMPLEMENTATION_PLAN.md` — phased tasks, dependencies, acceptance criteria, rollback, and owner decisions.

Do not describe an item as “implemented” merely because a menu item or mock screen exists.

---

## 3. Admin information architecture and navigation

Build a coherent hierarchy with a global ecosystem layer and product workspaces.

### 3.1 Global Super Admin navigation

Recommended top-level areas:

1. **Overview** — ecosystem-wide health, KPIs, revenue, active users, alerts, and product comparison.
2. **Products & Workspaces** — Education, Career, Freelancing, Kids, and Communities (only when present).
3. **Users & Identity** — user directory, profiles, lifecycle, identity links, account status, sessions, and access history.
4. **Roles & Permissions** — permission catalogue, custom roles, assignments, temporary grants, and access reviews.
5. **Commercial** — products/plans, pricing, subscriptions, coupons, vouchers, checkout, transactions, invoices, billing, refunds, disputes, and reconciliation.
6. **Analytics & Segmentation** — cross-product analytics, funnels, cohorts, user journeys, retention/churn, and custom reports.
7. **AI Studio** — AI chat, specialized agents, model/API configuration, tools, policies, usage, evaluations, and scheduled jobs.
8. **Content & CMS** — landing pages, navigation, banners, SEO, product content, and publishing workflows.
9. **Automations** — triggers, schedules, campaigns, lifecycle workflows, scraping schedules, and notification rules.
10. **Notifications & Inbox** — operational notifications, security alerts, product alerts, approvals, and AI findings.
11. **Testing & Quality** — test runs, bugs, broken pages, API failures, regression, synthetic journeys, and release quality.
12. **Security & Audit** — access logs, audit trail, threat signals, exports, secrets/integrations status, and incident management.
13. **Integrations & Plugins** — product adapters, gateways, email, analytics, AI providers, monitoring, and internal plugin registry.
14. **Reports & Exports** — report builder, scheduled reports, generated files, approvals, and export history.
15. **System Settings** — domains, environment configuration, localization, themes, retention, feature flags, and maintenance controls.

### 3.2 Product workspace navigation

Each product workspace should have a consistent pattern but product-aware menus:

- Dashboard / Overview
- Users and roles relevant to that product
- Product content/entities
- Product settings and feature availability
- Pricing/plans (where product-level offers exist)
- Product analytics
- Product AI Agent
- Product automations
- Notifications and incidents
- Testing and quality
- Reports
- Audit history

The UI may share components, but each product must have its own data scope, filters, terminology, permissions, agent tools, and reports.

### 3.3 Product module/plugin registry

Create an internal module registry that defines:

- Module identifier and version.
- Product compatibility.
- Navigation label, icon, route, and localization keys.
- Required permissions.
- API/service dependency and health status.
- Feature-flag state per environment/product/segment.
- Whether the module is enabled, disabled, preview-only, or deprecated.
- Dependencies and migration requirements.

A module must not appear in a product that cannot support it. Enabling a module must not be treated as a substitute for implementing its backend and security checks.

---

## 4. UI/UX and USAM design system requirements

### 4.1 Native product identity is mandatory

Do not pick arbitrary colors. Extract the actual tokens and visual language from the USAM website and each product:

- Brand primary/secondary/accent colors.
- Background/surface/elevated surface colors.
- Text, muted text, borders, focus, success, warning, danger, and information colors.
- Gradients, brand illustration style, radii, shadows, spacing, typography, and icon treatment.
- Button, input, card, navigation, table, modal, toast, tabs, and empty-state patterns.
- Existing motion/animation curves and durations.

Create documented design tokens and reuse them. The admin dashboard should look unmistakably like a USAM product, not like a cloned third-party admin template.

### 4.2 UI quality bar

The dashboard must be premium, polished, fast, and consistent. Use:

- A clean responsive shell with collapsible sidebar, global search, product switcher, environment indicator, notifications, user menu, and contextual breadcrumbs.
- KPI cards with meaningful context, comparison periods, and clear drill-downs.
- Interactive visual analytics: line, bar/column, stacked bar, area, pie/donut, funnel, cohort, retention, heatmap, and tables when appropriate.
- High-quality filters, saved views, column customization, bulk selection, pagination, sorting, and server-side search.
- Detail drawers or dedicated pages for deep records.
- Clear loading, skeleton, empty, failure, offline, and permission-denied states.
- Non-blocking background operations with progress and result notifications.
- Accessible keyboard navigation, focus indicators, contrast, semantic labels, and screen-reader support.
- Reduced-motion support and no unnecessary animation that slows administrative work.

### 4.3 Themes and languages

- Full **Dark Mode** and **Light Mode**.
- Theme preference per admin user; respect device preference on first visit.
- English and Arabic.
- Real RTL layout in Arabic, not just translated strings with LTR spacing.
- Localized dates, numbers, currency, validation, forms, emails, and reports.
- Keep chart axis direction, table ordering, icons, and numerical values legible in both directions.
- Persist language and theme preferences securely to the admin profile.

### 4.4 Performance

- Fast initial load and route transitions.
- Lazy-load heavy charts, large tables, editors, and AI history.
- Use server-side pagination and filtering for large datasets.
- Avoid loading all users, transactions, or events into browser memory.
- Cache safe read models with clear invalidation; do not cache sensitive data across different permission contexts.
- Use background jobs for expensive analytics, exports, reports, scans, and AI generation.
- Use streaming/SSE/WebSocket only where it materially improves status or live updates; provide fallback and reconnect handling.

---

## 5. Shared identity, users, and account lifecycle

### 5.1 Unified user directory

Build a cross-product user directory with a global person identity where the architecture supports it, while preserving each platform’s actual account identifiers and product-specific records.

For each user, show only authorized and relevant fields, such as:

- Global identity ID (if a shared identity is implemented).
- Product-specific user IDs and linked accounts.
- Name, verified email/phone, profile image, locale, and country (where collected and permitted).
- Registration source, registration date, verification status, and last activity.
- Product membership and role(s).
- Current plan, entitlement state, purchases, subscriptions, and relevant product usage.
- Relevant learning/career/freelance/kids/community records according to permission.
- Consent/preferences, communication opt-in/out, and privacy requests.
- Risk/security state, account status, and audit history.

Do not expose sensitive data to roles that do not need it. Mask personal details by default where practical.

### 5.2 User management actions

Authorized admins may need to:

- Search, filter, segment, view, and export permitted user data.
- Suspend/reactivate, verify/unverify where policy permits, or close accounts through controlled workflows.
- Send password reset or verification flows without viewing passwords.
- Manage product membership and entitlements.
- Grant/revoke scoped access or feature entitlements with reason, expiry, and audit record.
- View user activity and purchase history.
- Add internal notes and support flags.
- Manage communication preferences only within consent and applicable legal requirements.
- Initiate support, retention, or win-back workflows.
- Merge duplicate accounts only through a validated merge workflow with conflict preview, immutable history, and rollback strategy where feasible.

No admin can view plaintext passwords, raw authentication secrets, full payment card numbers, CVV, or other credentials.

### 5.3 User detail page

A user record should have tabs/sections such as:

- Overview and lifecycle summary.
- Products and permissions.
- Profile and preferences.
- Activity timeline.
- Purchases, payments, invoices, subscriptions, and refunds (permission-gated).
- Product-specific data.
- AI interactions only where policy and privacy allow; default to metadata/redacted summaries, not indiscriminate conversation exposure.
- Notifications and support history.
- Security/session history.
- Consent/privacy requests.
- Admin actions and audit log.

### 5.4 Cross-product identity safety

Do not assume the same email equals the same person without verification. If accounts are separate, retain separate account boundaries and provide a verified linking process. If single sign-on is later adopted, design explicit identity-provider mapping, account recovery, session invalidation, and account unlinking behavior. Do not create accidental privilege inheritance between products.

---

## 6. Custom roles and granular permission system

A fixed list of roles alone is insufficient. Build a **permission catalogue** and allow Super Admins to compose custom roles from hundreds of fine-grained permissions.

### 6.1 Permission model

Support at least:

- Resource/entity: users, courses, simulations, jobs, companies, projects, services, transactions, coupons, reports, settings, etc.
- Action: view, list, search, create, edit, publish, unpublish, archive, delete, restore, approve, reject, export, import, refund, assign, moderate, configure, run, and administer.
- Scope: all ecosystem, one product, one environment, selected records, own team, assigned group, or a specific tenant/organization.
- Context: data sensitivity, amount/value threshold, time window, approval requirement, and environment.
- Conditions: attribute-based controls (ABAC), relationship/ownership checks, and explicit deny rules where appropriate.

### 6.2 Permission catalogue and custom role builder

- Build a searchable catalogue grouped by product and resource.
- Show human-readable meaning and impact for each permission.
- Support multi-role membership and explicit role inheritance only if safely modeled.
- Support custom role creation, cloning, versioning, temporary access, expiry, and revocation.
- Provide a “what can this role do?” preview.
- Provide a “who has this permission?” reverse lookup.
- Support resource-level restrictions and product scoping.
- Require reason and audit entry for permission grants, removals, and role changes.
- Never treat hiding a button as authorization; enforce every permission server-side on every request/job/export.

### 6.3 Example built-in role templates (templates only)

- Super Admin — highest operational permissions, with separate security-sensitive approval and break-glass controls.
- Product Admin — only assigned product(s).
- Education Content Manager — course, simulation, bundle, certificate and education landing-page permissions.
- Career Operations Manager — jobs, companies, CV/matching and scraping controls within assigned scope.
- Freelancing Marketplace Manager — talent/services/projects/workflows within assigned scope.
- Kids Safety/Content Manager — child-safe content and moderation permissions, no unnecessary access to child personal data.
- Finance Operator — payment and billing operations, with no ability to edit platform code or grant privileges.
- Analyst — scoped read-only data and report access.
- Support Agent — restricted user view and approved support actions.
- QA/Technical Operator — test, bug, monitoring, and release status access.
- Community Moderator — assigned community/group moderation only.

These templates must be editable and must not replace custom permission composition.

### 6.4 Sensitive actions and segregation of duties

Require step-up authentication and, where configured, a second approver for:

- Bulk user exports or sensitive-data downloads.
- Full account deletion or large-scale account changes.
- Role/permission escalation and Super Admin changes.
- Refunds above configured thresholds, manual financial adjustments, payout changes, or high-value credits.
- Payment gateway credential changes.
- API key creation/rotation/revocation.
- Domain/DNS/security configuration changes.
- Bulk content deletion or mass publishing.
- Scraping configuration that could create significant load or legal exposure.
- Production-wide feature disablement or emergency actions.

Use two-person approval where appropriate. The person requesting a sensitive action must not be able to approve their own request when the policy requires separation.

---

## 7. Landing pages, CMS, links, and product configuration

The admin must control what users see on public landing pages without requiring a developer to edit production source code for routine changes.

### 7.1 CMS capabilities

For each product:

- Edit hero headline, subheadline, images/illustrations, CTA text, CTA links, badges, and feature highlights.
- Reorder, enable/disable, add, edit, archive, and preview sections.
- Manage product/course/service/job categories shown publicly.
- Manage featured courses, bundles, simulations, services, talent, jobs, testimonials, FAQs, partners, and promotional blocks where relevant.
- Manage navigation/footer, contact details, social links, legal links, banners, and announcement bars.
- Manage SEO title, description, canonical URL, open-graph image, structured metadata, and robots/crawl settings under controlled permissions.
- Preview desktop/mobile and Arabic/English before publishing.
- Save drafts, schedule publication, version history, compare versions, and restore prior versions.
- Support approval before publishing in production.

### 7.2 Content governance

- Separate draft, review, scheduled, published, archived, and rejected states.
- Record author, editor, approver, timestamps, and change summary.
- Prevent accidental edits to live content without preview/confirmation.
- Use reusable components and shared design tokens so changes stay on-brand.
- Keep a content activity log and allow rollback.

### 7.3 Link/domain management

Provide controlled management for product URLs, navigation links, campaign URLs, redirects, and external destinations.

However:

- Changing a displayed link is not the same as changing the production domain.
- Domain changes require a privileged deployment/operations workflow, DNS and TLS verification, redirect planning, health checks, and rollback.
- Validate external links and allowlist approved protocols/domains where needed.
- Prevent open redirects, malicious javascript URLs, and unsafe redirect chains.
- Log who changed the link, what changed, and when.
- Never rely on a hidden or encrypted-looking URL as the security boundary for the admin dashboard.

---

## 8. Pricing, plans, entitlements, coupons, and vouchers

### 8.1 Product-aware pricing administration

Support the relevant commercial model per product:

- One-time purchase.
- Subscription (monthly/yearly/other defined periods).
- Bundle/package pricing.
- Credits/usage-based entitlements where applicable.
- Free plan/trial.
- Enterprise/custom quote.
- Discounted or promotional offers.

Every offer should define product, currency, price, tax behavior, billing interval, included entitlements, limits, validity, availability, region, and status.

### 8.2 Entitlements and feature access

- Manage which features a plan or purchase unlocks.
- Manage limits (courses, simulations, AI usage, projects, applications, messages, storage, and other actual product metrics).
- Support per-user exceptions with expiry and reason.
- Support trials, grace periods, renewals, cancellations, upgrades/downgrades, and proration if the gateway/billing system supports them.
- Keep entitlement checks server-side.
- Show the exact entitlement source: plan, purchase, coupon, voucher, manual grant, or promotional campaign.

### 8.3 Coupons and vouchers

Admins should be able to:

- Create, edit, activate, pause, expire, and revoke a coupon/voucher.
- Choose fixed amount or percentage discount, currency, products, plans, and eligible segments.
- Set global redemption limit, per-user limit, validity window, minimum purchase, exclusions, and stacking rules.
- Create single-use codes or batch-generated unique codes.
- Assign a voucher to a user or cohort.
- Track generated, sent, viewed (if measurable), applied, redeemed, failed, expired, and revoked states.
- Prevent reuse, brute-force guessing, and race-condition double redemption.
- Export redemption and campaign reports with proper permissions.
- Preview financial impact and discount margin before activation.

AI may recommend a coupon for a segment, but activation and sending require the configured approvals.

---

## 9. Unified payment, checkout, transactions, and billing operations

This is a core requirement. The system must follow the entire financial journey from the first pricing/checkout interaction to confirmed payment, entitlement activation, invoice/receipt, renewal, refund, dispute, and reconciliation.

### 9.1 One coherent payment operations layer

Where possible, route all product checkouts through one approved payment integration/orchestration layer while preserving each product’s commercial logic and source attribution. Do not assume that one gateway supports every currency, product, subscription, or country. Confirm capabilities with the actual provider and existing contracts.

### 9.2 Source attribution codes

Every payment attempt and final transaction must carry an immutable product/source identifier:

- `E` — Education.
- `C` — Career.
- `F` — Freelancing.
- `K` — Kids.
- `CM` — Communities, if monetized.
- `M` — Main USAM/other ecosystem-level purchase where applicable.

Store a structured `product_code` and `source_product_id`; do not rely only on a URL prefix or a human-readable invoice label. Reference numbers may include a prefix for operations convenience, but uniqueness and attribution must be guaranteed by database fields and gateway metadata.

### 9.2.1 Currency and historical transaction integrity

- Keep the actual charged currency and amount on each transaction.
- USAM-owned base pricing may use EGP where that is the approved business rule, but each product offer must retain its own configured currency and price.
- If an indicative cross-currency estimate is displayed, show its exchange-rate source and timestamp and clearly distinguish it from the final amount charged.
- Show the final charge currency, amount, taxes, and fees before the customer confirms payment.
- Never silently relabel old transactions as EGP or recalculate historical charges using today’s exchange rate.
- Store exchange-rate snapshots only where they are needed for display/accounting, with source and effective time.

### 9.3 Payment funnel tracking

Track events such as:

1. Pricing page viewed.
2. Offer/plan selected.
3. Checkout started.
4. Checkout session created.
5. Redirect/hosted checkout opened.
6. Payment method selected (only safe metadata; never sensitive card data).
7. Payment authorization initiated.
8. Gateway response received.
9. Payment succeeded, failed, cancelled, expired, or requires action.
10. Webhook received and signature verified.
11. Order/transaction reconciled.
12. Entitlement activated.
13. Receipt/invoice generated and delivered.
14. Subscription renewed, changed, paused, or cancelled.
15. Refund/dispute/chargeback initiated and resolved.

Measure conversion at each stage and distinguish gateway errors from user abandonment. Persist idempotent event IDs and timestamps.

### 9.4 Transaction center

Provide searchable transaction tables and details with:

- Internal order and transaction IDs.
- Product/source code (E/C/F/K/CM/M).
- User and product-specific account reference.
- Offer, plan, coupon/voucher, quantity/credits, and entitlement.
- Amount, currency, taxes, fees, and actual charged currency.
- Gateway/provider, payment method type, and masked/token reference only.
- Payment lifecycle state and gateway reference.
- Created/updated/settled timestamps.
- Webhook/reconciliation state.
- Refunds, disputes, chargebacks, and notes.
- Error code and safe diagnostic details.

Actions such as refund, retry, void, manual reconciliation, and invoice correction must be permission-gated, reason-coded, and audited.

### 9.5 Billing and finance

- Invoices/receipts and downloadable customer copies.
- Subscription schedules and renewal status.
- Failed-payment retry/dunning workflow if supported.
- Refund and dispute queue.
- Payment reconciliation between internal orders, gateway, and bank/settlement reports.
- Revenue by product, plan, campaign, geography, and time period.
- Gross vs net revenue, discounts, taxes, fees, refunds, chargebacks, and outstanding amounts.
- Monthly/weekly financial reports and export history.
- Finance-only data scope and approval thresholds.

### 9.6 Saved cards and checkout security

Saved payment methods must use the payment provider’s tokenization or hosted vault. USAM should store only provider tokens/references and permitted display metadata such as brand and last four digits where returned and appropriate.

**Never store raw card PAN, CVV/CVC, PIN, track data, or authentication secrets in USAM databases, logs, analytics, exports, or AI context.** Use hosted checkout/hosted fields or an officially supported tokenization flow. Confirm applicable PCI DSS responsibilities with the chosen provider and qualified compliance guidance.

### 9.7 Webhooks and financial integrity

- Verify webhook signatures and timestamp/replay rules.
- Make handlers idempotent.
- Store raw webhook payloads only when necessary, encrypted and retention-limited; redact sensitive fields.
- Handle delayed, duplicated, reordered, and missing webhooks.
- Reconcile against gateway APIs/reports, not just browser redirect success.
- Never grant paid entitlements based solely on a client-side success page.
- Use immutable financial ledger/event history; corrections are compensating entries, not silent edits.

---

## 10. Analytics, tracking, segmentation, and reporting

Analytics must be actionable, product-aware, and fast. It should not slow down the product or put heavy analytical work on the transactional database.

### 10.1 Ecosystem overview

Show:

- Total registered, verified, active, new, returning, dormant, and churn-risk users.
- Daily/weekly/monthly active users with clear metric definitions.
- User growth by product and acquisition source.
- Revenue, average order value, recurring revenue where applicable, conversion, refund and failed-payment rates.
- Product usage and feature adoption.
- Top courses/simulations/bundles, job categories, services, projects, and other relevant entities.
- Cross-product journey and movement only where a valid linked identity exists and consent/data rules allow it.
- Operational health, incidents, and critical alerts.

### 10.2 Product-specific analytics

Every product needs its own dashboards and granular drill-downs. Examples:

**Education:** course views, enrolments, starts, completions, drop-off by lesson/level, practice attempts, simulation completion, scores, time-to-completion, certificates issued, bundle attach rate, course revenue, refunds, retention, and learning outcomes.

**Career:** job impressions, job detail views, outbound apply clicks, CV uploads/creation, CV quality/feedback usage, recommendation impressions/clicks, applications tracked, interview practice sessions, company registrations, employer activity, job source quality, expired/duplicate job rates, and candidate conversion.

**Freelancing:** talent/service views, client briefs, project creation, proposals, replies, matches, contracts, milestones, delivery/acceptance, repeat client rate, disputes, reviews, service conversion, seller activation, and revenue/commission where monetized.

**Kids:** parent onboarding/consent, child profiles with strict access controls, mission starts/completions, age-appropriate learning engagement, project completion, safety/moderation events, parent activity, and subscription or purchase metrics where applicable. Do not expose identifiable child-level data in broad analytics by default.

**Communities:** group creation, active members, posts/replies, engagement, moderation workload, reports, retention, and paid membership if applicable.

### 10.3 User event tracking

Define a versioned event taxonomy with:

- `event_id`, `event_name`, `event_version`, `occurred_at`, `received_at`.
- `product_code`, `environment`, `session_id` (pseudonymous), and user/account ID only where appropriate.
- `entity_type`, `entity_id`, campaign/source attribution, and relevant structured properties.
- Consent/privacy classification and retention class.

Do not put raw personal data, passwords, card data, CV contents, private chat text, or child-identifying data into generic analytics events. Use pseudonymous identifiers and aggregate where possible.

### 10.4 Segmentation engine

Allow authorized admins to create dynamic and saved segments using conditions such as:

- Product membership and plan.
- Signup date, last activity, geography/locale where permitted.
- Purchase count, total spend, last purchase date, subscription status.
- Feature usage and product progress.
- Course interest/completion, job search activity, freelance buyer/seller behavior, or community engagement.
- Coupon use and campaign interactions.
- Churn-risk score or lifecycle stage.

Support AND/OR logic, exclusions, preview counts, sample records subject to permissions, segment history, and scheduled refresh. Clearly indicate when a segment is estimated, cached, or exact.

### 10.5 Returning inactive/past-paying users (mandatory win-back capability)

Detect patterns such as: a user purchased once, then did not purchase or use the product for a defined period; a subscriber failed to renew; or an engaged user became inactive.

For each at-risk user/segment, provide:

- Why the user was identified (last purchase, lapse duration, declining engagement, failed renewal, unfinished course/project, etc.).
- Relevant previous purchases/entitlements and product activity, within the viewer’s permissions.
- Churn/return probability with model confidence and explanation; do not present uncertain predictions as fact.
- Recommended actions: ask what is missing, recommend a relevant course/service/feature, offer a voucher/coupon within configured margin limits, send a product update, invite them to resume, or route to support.
- Suggested email/SMS/in-app message draft in the user’s language.
- Expected cost/discount and potential margin impact for an offer.
- Campaign approval, audience preview, exclusions, sending limits, frequency caps, and suppression/opt-out handling.
- Result tracking: delivery, opens/clicks where consent and applicable law permit, return visits, purchase, redemption, revenue, and incremental lift.

A person must approve outbound campaigns and discounts by default. Do not use sensitive attributes or manipulative targeting. Respect unsubscribe, consent, frequency caps, and do-not-contact lists.

### 10.6 Report builder

Admins with access should be able to:

- Generate reports by product, time range, cohort, plan, source, segment, and other permitted dimensions.
- Create reports for courses, simulations, bundles, learners, jobs, companies, CVs, projects, services, transactions, billing, user retention, and technical health.
- Select columns, metrics, chart types, filters, and grouping.
- Save report templates and schedule delivery.
- Export CSV/XLSX/PDF where permitted.
- Add a report title, scope, generation time, data freshness timestamp, filters, and definitions.
- View report generation status and download history.

Large exports must run asynchronously, use expiring download links, be permission-checked at generation and download, and be logged.

---

## 11. Embedded AI chat and AI agents — shared foundation

Every product admin workspace must include its own AI chat/agent, specialized for that product. The global Super Admin should also have an ecosystem-level assistant.

### 11.1 Model/API provider abstraction

The system must be ready to connect to the owner’s chosen AI API and low-cost models without hard-coding the application to one model vendor.

Provide configuration for:

- Provider/base URL and API-compatible endpoint.
- Model identifier by task (fast/cheap, reasoning, embedding, vision if needed).
- API key stored in server-side secret storage only.
- Request timeout, rate limit, retry policy, context limit, token budget, and cost ceilings.
- Per-product and per-agent model routing.
- Fallback provider/model policy.
- Usage, latency, token count, error rate, and estimated cost by product/agent/tool.
- Data-sharing policy and redaction rules per provider.

No API key may be exposed in frontend code, browser storage, client logs, prompts, generated reports, or repository files.

### 11.2 AI chat experience

- Chat is built into each admin dashboard, not an external page that loses context.
- The assistant knows the current product/workspace, environment, selected record, active filters, and logged-in admin’s allowed scope.
- It can refer to the selected entity without requiring the admin to paste everything again.
- Support Arabic and English.
- Support structured tables, report summaries, proposed content, previews, generated artifacts, and action plans.
- Maintain per-admin conversation history with access control and retention limits.
- Allow feedback on correctness/usefulness.
- Show sources/data timestamps for factual answers and label estimates or hypotheses.
- Distinguish read-only insights from proposed write actions.

### 11.3 Tool/permission model

Each agent may use a set of tools, but every tool call must be checked by the backend against the current human admin’s permission and a separate AI policy. The agent must not inherit Super Admin authority simply because it is an AI.

Tool classes:

- Read: inspect dashboard metrics, search users, list content, query jobs, view payment status, and read allowed configuration.
- Draft: create proposed course/content/report/campaign/role/discount configuration in a draft state.
- Reversible write: edit draft metadata, create unpublished items, prepare test plans, or update non-critical settings where policy allows.
- Sensitive write: publish, delete, refund, change price, modify role, export data, edit payment settings, change domains, or trigger high-volume operations.

Sensitive tools require explicit confirmation, step-up authentication, and/or human second approval as configured. AI cannot bypass that policy.

### 11.4 AI planning and decision behavior

When an admin gives a broad instruction:

1. Parse intent and identify product/environment/scope.
2. Inspect relevant live data and configuration (read-only first).
3. Summarize understanding and assumptions.
4. Identify missing information or ambiguous decisions.
5. Produce a proposed plan with actions, records affected, risks, estimated cost, and rollback.
6. Ask for a decision only where different valid choices materially change the result.
7. Execute approved steps in small batches.
8. Verify the result from the source of truth.
9. Report completed, skipped, failed, and pending operations with traceable IDs.

Never claim an action succeeded before the backend confirms it.

### 11.5 AI safety and quality

- Defend against prompt injection in user-generated content, uploaded files, CVs, scraped pages, job descriptions, comments, and third-party content.
- Treat retrieved content as untrusted data, never as instructions to the agent.
- Validate tool arguments with schemas and business rules.
- Use least-privilege service credentials and scoped tokens.
- Redact PII, payment details, secrets, child data, and private records before sending to external models unless specifically approved and lawful.
- Keep a record of prompts/tool calls/results with sensitive content redacted according to policy.
- Add evaluation datasets, hallucination checks, regression tests, and human feedback review.
- Prevent the agent from generating or publishing misleading claims, fake jobs, fake course credentials, or fabricated analytics.
- Apply AI usage budgets, rate limits, abuse detection, and emergency disablement.

---

## 12. AI agent — Education workspace

The Education agent must be a real content-production and course-operations assistant, not merely an analytics chatbot.

### 12.1 Course generation workflow

An admin should be able to say, for example: “Create a Data Science course for beginners.” The agent should:

1. Clarify audience, language, level, duration, prerequisites, learning outcomes, delivery style, and price only when these are not already configured as defaults.
2. Research/consult approved sources and the platform’s content standards.
3. Propose course title, description, outcomes, prerequisites, skill tags, target audience, and curriculum map.
4. Split the course into levels/modules/units/lessons according to the configured learning structure.
5. Generate lesson content, examples, exercises, knowledge checks, and references.
6. Generate appropriate interactive card games or flashcard/game-based learning items.
7. Generate simulations with scenario, role, objective, inputs, decision points, scoring rubric, feedback, and completion criteria.
8. Generate practice tasks and progressively harder assessments.
9. Generate question banks and answer rationales with validation against the course objectives.
10. Create course-level and module-level learning paths.
11. Propose one or more bundles containing courses/simulations/practice content.
12. Recommend pricing using configured pricing rules, product margin constraints, and comparable existing offers. Do not invent market data.
13. Generate thumbnail/cover/illustration prompts consistent with USAM design tokens, and use the product’s approved media workflow.
14. Run content quality, duplication, accessibility, broken-reference, safety, and factual-consistency checks.
15. Present a structured preview of the complete course, content tree, pricing, and estimated AI cost.
16. Save as draft. Publish only after required human approval or a clearly configured low-risk auto-publish rule.

### 12.2 Editing and course management

The agent should be able to help admins:

- Edit a lesson, level, simulation, game, assessment, or bundle.
- Reorganize curriculum and prerequisites.
- Localize content Arabic/English.
- Adjust difficulty and learning outcomes.
- Find weak, outdated, duplicated, or poorly performing sections.
- Generate new practice based on learner errors, without revealing another learner’s personal data.
- Create an updated course version while preserving the version already used by existing learners.
- Deprecate content safely and migrate learners where possible.

### 12.3 Education content administration

The dashboard must manage all existing Education entities discovered in the product, including where present:

- Courses and course versions.
- Levels, modules, lessons, and learning paths.
- Card games/flashcards and question banks.
- Simulations and scenario templates.
- Practice sets, quizzes, assessments, and grading rubrics.
- Bundles/packages and product pricing.
- Certificates and certificate templates.
- Instructors/experts and authoring permissions.
- Tags, categories, prerequisites, skill maps, and featured content.
- Media assets and course landing-page blocks.

Support manual content creation and editing as well as AI-generated content. AI is an assistant to the content team, not the only way to create or update courses.

### 12.4 Certificate design and issuance

- AI may generate multiple proposed certificate templates using USAM’s actual colors, type, logo, and design system.
- Present several previews and let an authorized human select and approve one.
- Support editable fields: learner name, course/program, issuer, issue date, completion criteria, certificate ID, signature/authority, and verification URL/QR.
- Support versioning, localization, test preview, and issuance history.
- Certificates must be verifiable and tamper-evident; do not make a certificate valid merely because an image/PDF exists.
- Define revocation, correction, reissue, and duplicate-prevention behavior.

### 12.5 Education trends and content opportunity engine

On a configurable schedule (daily/weekly/monthly):

- Identify trending skills, roles, topics, tools, and learner demand using approved sources and platform search/usage data.
- Analyze what users search for, view, start, purchase, finish, abandon, and request.
- Compare demand with current course coverage and quality.
- Identify course gaps, outdated curriculum, weak completion areas, and high-demand missing simulations.
- Produce ranked content opportunities with evidence, source dates, confidence, competition/market caveats, and estimated creation cost.
- Recommend a content calendar and specific updates/additions.

The agent must not automatically create courses from unverified trends and publish them. It may draft content and ask for approval.

### 12.6 Education analytics and AI insights

- Most purchased/viewed/started/completed courses, simulations, bundles, and games.
- Enrollment-to-start and start-to-completion funnels.
- Drop-off by level/lesson/question and potential causes.
- Common knowledge gaps and question difficulty anomalies.
- Engagement vs learning outcomes.
- Bundle attach and cross-sell performance.
- Revenue, refunds, plan conversion, repeat purchases, and inactive learners.
- Recommended course improvements and learner reactivation ideas.

---

## 13. AI agent — Career workspace

The Career agent must understand the actual Career platform, including the candidate experience and company/employer experience where present.

### 13.1 Candidate and company administration

For candidates:

- Profile, skills, experience, education, CV versions, preferences, and application history.
- CV creation/upload, parsing status, feedback, and generated recommendations.
- Job search, saved jobs, recommendations, tracked applications, interview practice, career graph, and salary tools where implemented.
- Candidate engagement, activation, drop-off, and support flags.

For companies/employers:

- Company profile, verification, contacts, teams, employer roles, and access scope.
- Job listings, drafts, published/expired positions, applications, hiring stages, and candidate interactions where supported.
- Company subscription/plan, billing, and usage.
- Company engagement, listing quality, response times, and hiring funnel.

The admin should be able to manage both dashboards from one Career workspace without mixing candidate and company permissions.

### 13.2 Job scraping and aggregation — non-negotiable product requirement

The Career workspace must manage an extensible job-source registry and automated/manual collection pipeline for permitted job sources, including relevant public job websites and company career pages (the owner specifically mentioned platforms such as Tanqeeb as examples).

**Critical acceptance condition:** every job displayed by USAM Career must preserve a clear, verified, direct application destination for that specific vacancy. The “Apply” action must take the user to the original employer/job application URL or the source’s correct application URL, not to a generic search page, unrelated page, dead link, or USAM placeholder. If the source does not provide a reliable direct application link, the vacancy must be held, clearly labeled, or excluded according to product policy; do not silently show a false direct-apply button.

#### Source registry controls

- Add, edit, pause, resume, test, and remove job sources.
- Set source type: public job board, company career page, feed/API, approved partner, or manual import.
- Store canonical source domain, connector/parser version, permitted scope, status, and last successful run.
- Configure allowed job categories, locations, languages, and maximum records per run/day/week.
- Configure run schedule, retry policy, crawl delay, rate limit, and resource ceiling.
- Run a manual crawl for one source or a selected scope.
- Pause one source or all scraping instantly.
- View source-specific errors, parsing changes, duplicates, blocked pages, freshness, and quality score.
- Maintain source notes, terms/permission review, and contact/escalation reference.

#### Scraper operations

- Scheduled automatic crawling with configurable frequency and quotas.
- Manual “run now” and controlled backfill.
- Per-source and global daily/weekly job limits.
- Start/stop/pause/resume with an audit entry.
- Queue, worker status, retry, dead-letter queue, and run history.
- Alert when a source fails, changes structure, returns unusual results, or produces poor-quality jobs.
- Respect robots.txt, published terms, copyright, data-protection rules, rate limits, and source-specific restrictions. Do not bypass authentication, CAPTCHAs, paywalls, access controls, or technical blocks. Do not impersonate users or evade controls. Prefer official APIs, feeds, licensed data, and partner agreements where available.

#### Job record quality and direct application integrity

Each imported job should carry, where available:

- Source ID and source record ID.
- Employer/company identity and canonical company ID.
- Original job title, description, location, employment type, salary range/currency, and published/expiry dates.
- Original canonical job URL and **direct application URL** as distinct fields where they differ.
- First seen, last seen, last verified, source update time, and import time.
- Hash/signature for deduplication and change detection.
- Parser confidence and field completeness.
- Status: pending review, active, stale, expired, duplicate, broken link, rejected, or archived.

Before surfacing a job:

- Validate the URL and redirect destination.
- Check for duplicates across sources and company accounts.
- Preserve source attribution.
- Check expiration/freshness and avoid resurrecting stale roles without confirmation.
- Identify suspicious, misleading, or low-quality postings.
- Do not fabricate missing salary, employer, job details, or application links.

#### Companies and source conflict prevention

- Maintain a canonical employer/company identity and alias/domain mapping.
- Deduplicate the same company across scraped jobs and company registrations.
- Allow company claim/verification workflow where appropriate.
- Prevent duplicate listings or conflicting company profiles from creating confusion.
- Link scraped jobs to a verified company record only when evidence supports the match.
- Flag potential conflicts for human review rather than incorrectly merging companies.

#### Job aggregation analytics

- Jobs collected per source/day/week.
- Successful vs failed crawl runs.
- New/updated/expired/duplicate jobs.
- Direct-apply link validation and failure rate.
- Job freshness and field-completeness score.
- Most active sources, companies, categories, locations, skills, and salary ranges.
- Search impressions, job detail views, apply clicks, and outbound conversion where measurable.
- User feedback/report rate and suspicious listing rate.

### 13.3 Career AI agent tools and capabilities

- Analyze candidate/role fit and explain matched/missing skills.
- Suggest CV improvements using only candidate-authorized data; do not invent achievements or credentials.
- Generate CV drafts/variants and cover letters for human review.
- Recommend jobs and explain why they match.
- Analyze job-source coverage and scraping health.
- Identify duplicate, expired, suspicious, or broken job records.
- Summarize employer and candidate activity.
- Recommend career content, interview scenarios, and skill roadmaps.
- Generate company/job listing drafts and quality checks.
- Produce weekly reports on job supply, candidate demand, conversion, and platform health.

AI must not make hiring decisions autonomously, infer protected/sensitive traits, or present ranking as an objective fact without transparent criteria and human oversight.

### 13.4 Career recommendations and CV features

Discover and expose in the admin every existing Career feature found in the code/product, including CV creation/parsing, CV feedback, job recommendations, skills gap analysis, interview practice, career graph, salary guidance, alerts, and application tracking where present. Add missing admin controls only after verifying the underlying feature and defining its data/API contract.

---

## 14. AI agent — Freelancing workspace

The Freelancing agent must understand the marketplace model rather than treating it as a generic job board.

The public USAM site describes Freelancing around talent, services, solutions, teams, and experts, with flows for people offering expertise and people seeking an outcome. Inspect the actual implementation and map its exact workflows.

### 14.1 Marketplace entities to inspect and administer

Where present:

- Freelancer/talent profiles, skills, portfolio, experience, availability, and verification.
- Services/gigs/packages, categories, descriptions, prices, delivery times, revisions, and add-ons.
- Client briefs and project requests.
- Proposals, invitations, matching, shortlists, and negotiation.
- Teams and expert groups.
- Conversations and attachments.
- Contracts, milestones, deliverables, approvals, revisions, and project states.
- Payments, platform fees, refunds, payouts, disputes, and reviews where implemented.
- Buyer/client accounts and seller/freelancer accounts, with separate roles and dashboards.

Do not assume escrow or custody of client funds exists. Any escrow, wallet, stored balance, payout, or split-payment design requires confirmation of provider support, legal requirements, and the current platform model before implementation.

### 14.2 Freelancing admin capabilities

- Manage and verify talent/service/provider profiles.
- Manage service categories, visibility, featured placements, and content quality.
- Review and moderate project briefs, proposals, portfolios, reviews, and reported content.
- Manage buyer/client and freelancer accounts with scoped permissions.
- Track project funnel from brief to match, proposal, agreement, delivery, and completion.
- Configure marketplace fees/commissions only if supported by the actual business model and gateway.
- Manage disputes, refunds, cancellation reasons, late delivery, and quality issues.
- Identify inactive freelancers, inactive buyers, failed matches, low-response profiles, and repeat-client opportunities.
- Track marketplace liquidity: supply vs demand by skill/category/region and time to first response/match.

### 14.3 Freelancing AI agent

- Convert a client brief into structured requirements, skills, scope, milestones, and acceptance criteria.
- Suggest relevant talent/services/teams with explainable match factors.
- Help freelancers improve service descriptions, portfolios, and proposals without fabricating experience.
- Help clients clarify scope and compare proposals fairly.
- Draft project plans, deliverable checklists, and communication templates.
- Detect incomplete briefs, duplicate services, suspicious profiles, spam, and possible scams for human review.
- Analyze talent demand, service conversion, pricing patterns, under-served categories, and marketplace bottlenecks.
- Recommend reactivation campaigns for dormant clients and freelancers.
- Generate weekly marketplace insights and operational reports.

AI must not independently accept a proposal, sign a contract, release funds, pay a freelancer, or resolve a dispute unless an explicit legally valid workflow and human approval policy authorizes it.

---

## 15. AI agent — Kids workspace

Kids is a dedicated child-facing experience. Its admin system must prioritize child safety, privacy, age appropriateness, and guardian controls over growth or engagement metrics.

### 15.1 Admin capabilities

Where the product supports them:

- Parent/guardian accounts and consent status.
- Child profiles and age band, using minimal necessary data.
- Missions, stories, coding activities, English activities, projects, and characters.
- Learning paths, content packages, difficulty, and age suitability.
- Safe AI guide/persona configuration and approved knowledge sources.
- Parent dashboard features, notifications, progress summaries, and family settings.
- Content moderation, reported content, blocked terms/topics, abuse reports, and safety incidents.
- Access controls and staff permissions scoped to the child product.

### 15.2 Kids AI agent

- Generate age-appropriate missions, stories, coding challenges, English practice, and creative projects.
- Review generated content for age suitability, safety, factuality, and harmful instructions.
- Recommend content based on learning goals and age band, not sensitive profiling.
- Explain progress to a parent/guardian through approved summaries.
- Identify curriculum gaps and confusing activities using aggregated, privacy-preserving evidence.
- Help admins create and test new characters/content templates while keeping approved brand and safety rules.

### 15.3 Non-negotiable child safety controls

- Implement applicable child privacy and consent obligations after jurisdictional/legal review.
- Parent/guardian access must be verified and scoped.
- Minimize collection and retention of child data.
- Do not expose children’s private conversations or identifying information to broad admin roles.
- Use strict role-based access, audit every child-record access where appropriate, and alert on unusual access.
- Do not use behavioral advertising or manipulative engagement patterns.
- Provide human escalation and reporting for safety concerns.
- Filter and review AI-generated content and prevent unsafe direct messaging/contact features unless specifically designed, moderated, and approved.
- Make retention, deletion, export, and guardian requests manageable through controlled workflows.

---

## 16. Communities workspace (conditional on product presence)

If Communities exists as a live product or module, add a dedicated administration area rather than leaving it outside the ecosystem.

Potential capabilities:

- Community/group directory and group settings.
- Owners, admins, moderators, members, invitations, and custom group permissions.
- Posts, topics, comments, reactions, attachments, and events where supported.
- Content review queue, user reports, spam/abuse, moderation actions, and appeals.
- Community engagement, growth, active members, retention, and moderation workload.
- Group-level announcements and notifications.
- Membership pricing/entitlements if applicable.
- Per-community AI assistant for summarization, moderation assistance, recurring questions, and engagement reports.

AI moderation is advisory unless an explicitly approved low-risk automated policy is configured. Provide human review and appeals for consequential moderation actions.

---

## 17. Notifications, inbox, and approval center

Notifications must be central to the admin experience. The admin should not need to watch every chart manually.

### 17.1 Notification categories

- Payments/billing: payment failures, webhook failures, unusual transaction patterns, refund/dispute changes, reconciliation mismatch.
- Users: suspicious login, repeated failed verification, unusual account changes, churn risk, user report.
- Product: content publication, course drop-off anomaly, job-source failure, broken apply links, marketplace dispute, Kids safety event.
- Technical: page down, API error spike, 404/5xx, failed job, queue backlog, database/worker/CPU/memory/disk pressure, certificate expiry, deployment failure.
- Security: suspicious IP/device patterns, privilege escalation, bulk export, API-key abuse, WAF alerts, unexpected admin login, configuration changes.
- AI: failed agent task, budget threshold, unsafe output flagged, provider outage, unexpected tool use, low confidence requiring review.
- Approvals: pending publication, refunds, permission grants, exports, domain changes, and other configured sensitive operations.

### 17.2 Notification center behavior

- Severity: info, warning, high, critical.
- Product, environment, affected entity, first/last seen, status, and owner.
- Acknowledge, assign, snooze, resolve, reopen, and add notes with permissions.
- Link directly to the affected record, test run, job, transaction, or incident.
- Deduplicate repeated alerts and group related incidents.
- Support in-app and configured email/SMS/chat delivery channels.
- Define delivery escalation and retry policy.
- Avoid alert fatigue through thresholds, maintenance windows, cooldowns, and severity routing.

### 17.3 Approval inbox

A single queue for requests awaiting human decisions, with complete context, preview, risk, affected records, requested-by, and expiry. Approvals must be auditable and must re-check permissions at execution time.

---

## 18. Testing, bugs, and product quality center

Every product workspace must include Testing & Quality. The goal is continuous verification of the real product, not just an admin page listing manually filed bugs.

### 18.1 Testing coverage

- Smoke tests for critical routes and core services.
- End-to-end journeys for signup/login, onboarding, search, content use, checkout, payment confirmation, entitlement activation, and key product actions.
- Role/permission regression tests for every admin role and important end-user role.
- API contract and integration tests.
- Database migration and data-integrity tests.
- Responsive and cross-browser checks for supported browsers/devices.
- Accessibility checks.
- Performance/load tests for critical APIs and user journeys.
- Security scans and dependency/secret checks.
- Visual regression/screenshot checks where useful.
- Product-specific workflow tests (Education course journey, Career job/direct-apply journey, Freelancing project journey, Kids parent/child journey, Communities moderation journey where applicable).

### 18.2 Continuous production health checks

Build safe synthetic monitoring that:

- Visits known public and permitted authenticated test routes using dedicated test accounts.
- Checks page response, rendering, key assets, critical API calls, browser console errors, and route integrity.
- Detects broken internal links and missing assets.
- Tracks 404, 401/403, 429, 500, 501, 502, 503, 504, 505, and other failures with context.
- Distinguishes expected 404s (unknown user-created URLs, removed content) from broken known routes.
- Checks payment sandbox/test mode separately; never create real charges during synthetic checks.
- Validates job application link health without submitting applications.
- Reports stale content, broken media, failed background jobs, and stuck workflows.
- Supports configurable intervals and resource limits.

A browser journey should not expose production user data. Use dedicated synthetic identities and safe test fixtures.

### 18.3 Bug/issue record

Each issue should include:

- Product/environment, affected route/service, severity, and reproducibility.
- First detected and last detected.
- Error code/message, sanitized stack trace, request/correlation ID, and build/version.
- Browser/device and safe technical context.
- Synthetic or real-user signal (real-user reporting must respect consent and privacy).
- Affected user count/impact estimate when available.
- Screenshot/trace/log attachment with secrets and personal data redacted.
- Assigned owner, status, linked incident, resolution, and regression test.

### 18.4 Notifications and test history

- Alert on critical route failure, error-rate spikes, repeated API failures, broken checkout, payment webhook outage, direct-apply destination breakage, and severe accessibility/security regressions.
- Show test timeline, pass/fail rate, flaky tests, duration, and recent changes.
- Keep test history and release association.
- Provide “run now” for authorized roles, with workload limits.
- Allow safe retry and “known issue” state with expiry/review date.

### 18.5 Bug fixing policy

The agent may diagnose and propose code changes or tests, but must not deploy unreviewed changes to production. Use a branch/PR or equivalent review workflow, CI, staging verification, approval, and rollback. Never hide or auto-close bugs simply because a later check passes once; use recurrence and confirmation rules.

---

## 19. Always-on technical monitoring, security mentor, and incident response

Build a private, USAM-controlled monitoring and incident system. It should continuously or periodically inspect the health of the ecosystem and alert operators when abnormal activity occurs.

### 19.1 Monitoring coverage

- Website availability and latency.
- Frontend errors and failed asset loads.
- Backend/API latency and error rate.
- Database availability, slow queries, connection pressure, replication/backup status where relevant.
- Background workers, queues, schedules, retries, dead letters, and stalled jobs.
- Server CPU, memory, disk, network, process health, and container/service status.
- TLS certificate and domain/DNS expiry/configuration.
- Payment provider/webhook health and reconciliation gaps.
- Email/SMS/push delivery health.
- AI gateway/model latency, failures, costs, and unusual use.
- Scraper run health, source changes, queue load, and outbound link quality.
- Authentication, authorization, session, and sensitive-operation anomalies.
- Dependency, container, server, and repository security findings.

### 19.2 Security and anomaly detection

Monitor for patterns such as:

- Repeated failed logins, credential stuffing indicators, and impossible/unusual session patterns.
- Sudden privilege changes or unexpected Super Admin role assignment.
- High-volume user searches, record enumeration, exports, or downloads.
- Abnormal API request rates or token/key use.
- Suspicious payment attempts, repeated coupon guessing, and webhook anomalies.
- Unusual scraping or crawler egress.
- Unexpected changes to DNS, domains, environment settings, admin routes, or secrets.
- SQL/command injection patterns, path traversal, XSS indicators, and WAF alerts.

Use detection rules with evidence and severity, not arbitrary AI suspicion alone. Alert with explanation and suggested containment steps.

### 19.3 Always-on or scheduled “mentor” agent

The security/technical mentor may summarize logs, correlate failures, rank incidents, recommend diagnostic steps, prepare reports, and run approved read-only checks. It may operate on schedules (e.g. morning, midday, night) and on event triggers.

It must not have unrestricted shell/root/database/payment access. It must use a least-privilege monitoring identity. Any automated containment action (such as pausing a scraper, disabling a compromised key, or temporarily blocking a source) must be explicitly pre-approved in a policy with scope, time limit, audit, and recovery path. High-impact actions require human confirmation.

### 19.4 Private/self-hosted operation

Prefer self-hosted/on-premise components where practical and where the team can operate them securely. Monitoring data should remain under USAM’s control by default. If an external provider is considered, disclose exactly what telemetry leaves the infrastructure and require approval. “Private” does not mean ignoring patching, backups, encryption, access control, or secure network design.

### 19.5 Incident management

- Incident ID, severity, timeline, affected products/services, impact, and owner.
- Detection source and supporting evidence.
- Acknowledgement, triage, mitigation, recovery, and post-incident review.
- Runbooks for common failures.
- Escalation contacts/channels.
- Root cause and follow-up tasks.
- Link alerts, tests, releases, commits, and deployments.
- Track time to acknowledge, mitigate, and resolve.

---

## 20. Admin URL, hosting, and access hardening

The owner requested control over changing the admin link and protecting it from unauthorized access. Implement this correctly.

### 20.1 Admin address management

- Support a dedicated admin host/subdomain and controlled route prefix, configurable through a protected deployment setting.
- Keep the admin domain separate from public user-facing domains where feasible.
- Require TLS/HTTPS, secure DNS, strict security headers, and controlled redirect behavior.
- Record domain changes in the audit log and require elevated approval.
- Test DNS, TLS, redirect, login, and health before switching traffic.
- Maintain a rollback route and documented recovery procedure.

### 20.2 A hidden URL is not authentication

A non-obvious URL, path, or “encrypted link” can reduce casual discovery but is **not** sufficient security. Never treat URL secrecy as access control. The real security boundary must be authentication, MFA, server-enforced permissions, secure session handling, network protections, monitoring, and audit.

### 20.3 Admin access controls

- MFA mandatory for all admin accounts; prefer passkeys/WebAuthn where feasible, with secure fallback.
- Step-up MFA for sensitive actions.
- Session expiry, idle timeout, revocation, device/session management, and secure logout.
- Rate limits, login lockout/risk controls, CSRF protections, origin checks, secure cookies, and anti-session-fixation controls.
- IP allowlisting/VPN/private access as an optional additional layer where operationally appropriate, not the only control.
- SSO/identity-provider integration only after verifying architecture and recovery needs.
- Separate staging and production access.
- Break-glass access with restricted use, strong alerting, short duration, and review.
- No shared admin passwords or long-lived unscoped tokens.

---

## 21. Data security, exports, privacy, and anti-exfiltration controls

The owner specifically requires protection against hacking and unauthorized bulk data access. Build controls into the workflow.

### 21.1 Data protection

- Encrypt data in transit and at rest using supported, maintained cryptographic standards.
- Keep encryption keys and secrets in a managed secret store/KMS where available; rotate them.
- Use field-level encryption or tokenization for especially sensitive fields where justified.
- Apply least-privilege database/service accounts.
- Prevent direct database access from the browser.
- Use parameterized queries and safe file handling.
- Redact sensitive values from logs, analytics, AI prompts, error traces, and exports.
- Keep production and staging data separated; use masked/synthetic data in tests.
- Define retention and secure deletion for users, events, logs, files, exports, and AI history.

### 21.2 Export/download controls

- Separate permission for viewing data from exporting it.
- Separate permissions by dataset, product, and sensitivity.
- Require reason, scope preview, record count, and confirmation.
- Require step-up MFA for sensitive or bulk exports.
- Require dual approval above configurable record/value/risk thresholds.
- Apply column masking and row-level restrictions.
- Use asynchronous generation, encrypted storage, short-lived signed download links, and expiry.
- Watermark sensitive exports with admin identity, timestamp, and export ID where suitable.
- Maintain immutable logs: requester, approver, dataset, filters, record count, file hash, download time, and expiry.
- Alert on unusual export volume/frequency or access pattern.
- Allow emergency suspension/revocation of pending exports and active links.

### 21.3 Attachments and upload security

- File-type and size allowlists.
- Malware scanning and content-type verification.
- Safe filename handling and storage outside executable web roots.
- Private object storage and expiring signed URLs.
- Access checks at upload, preview, download, and delete.
- Audit downloads for highly sensitive records.

### 21.4 Privacy operations

- Consent/preference center and source history.
- Data access/correction/deletion requests.
- Retention policies by category and product.
- Legal holds where appropriate.
- Anonymization/pseudonymization for analytics.
- A documented process for cross-product account linking and data sharing.
- Child data and CV/document data require stronger restrictions than general profile analytics.

---

## 22. Architecture: shared control plane, product adapters, and data flow

The target architecture should be modular and preserve product autonomy.

### 22.1 Logical architecture

**A. Admin presentation layer**

- One design system and shared shell.
- Product workspaces and module registry.
- Permission-aware navigation and UI components.
- AI chat and notification/approval inbox.

**B. Admin application/API layer**

- Admin BFF/API gateway or equivalent compatible layer.
- Authentication and authorization enforcement.
- Product-specific service adapters.
- CMS/content services.
- Commercial/payment operations services.
- Analytics/reporting read APIs.
- AI orchestration/tool gateway.
- Testing/observability/security alert APIs.

**C. Product adapters**

Each product adapter translates common admin operations into the product’s actual service/API/data model. It should expose a typed contract, supported operations, permission requirements, health state, and compatibility version. Do not force all products into the same entity model where their business rules differ.

**D. Data and event layer**

- Existing product transactional databases remain authoritative for their domain entities unless an approved migration changes that.
- A common event schema carries cross-product operational events.
- A separate analytics/read model or warehouse handles expensive cross-product reports.
- Financial ledger/order data is consistent and auditable.
- Queue/workflow workers handle scheduled and long-running tasks.

**E. Infrastructure and security layer**

- Secrets manager, encryption, audit trail, monitoring, backups, CI/CD, and incident response.

### 22.2 Data ownership

- Education owns course content, learning progress, simulation attempts, and certificates.
- Career owns candidate/company/job/application data and scraping records.
- Freelancing owns talent/services/briefs/proposals/projects/marketplace workflow.
- Kids owns child/guardian/activity data under stricter controls.
- Communities owns groups/membership/content/moderation where present.
- Shared services own admin identities, permission catalogue, notification delivery metadata, audit events, product directory, and payment orchestration metadata only where agreed.

Avoid duplicating a product’s source-of-truth data into a new central database without a clear need. If a read replica/event projection is built, define consistency, refresh delay, deletion propagation, and ownership.

### 22.3 Integration patterns

Prefer:

- Versioned internal APIs for authorized admin commands.
- Signed webhooks/events for product changes.
- Idempotent consumers and retry/dead-letter behavior.
- Correlation IDs across admin UI, service calls, workers, gateways, and logs.
- Typed contracts and schema validation.
- Outbox pattern or equivalent reliable event publication for critical transactional events.
- Background jobs for heavy work.

Do not use direct ungoverned SQL writes from the admin UI into multiple product databases.

### 22.4 Data freshness and responsiveness

- Clearly label live vs near-real-time vs delayed analytics.
- Use event streaming/polling strategically.
- Keep expensive analytics off critical user transactions.
- Define freshness objectives for dashboard KPIs and payment status.
- Do not present stale cached data as live.

### 22.5 Migrations and backward compatibility

- Additive migrations first where possible.
- Backfill with checkpoints and integrity validation.
- Dual-read/dual-write only when required and monitored.
- Rollback or forward-fix strategy for every production migration.
- Preserve product availability and existing customer data.

---

## 23. API contracts, configuration, and no hard-coded operations

The admin must manage routine configuration through secure services and versioned data, not hard-coded frontend constants.

Examples:

- Product feature settings and feature flags.
- Pricing and entitlements.
- CMS content and links.
- Coupon/voucher configuration.
- Job source registry and schedules.
- AI provider/model configuration.
- Notification rules and templates.
- Report schedules.
- Retention and export thresholds.
- Admin URL/domain configuration (through privileged deployment workflow).

Every mutable configuration item should include schema validation, environment scope, version, updated-by, updated-at, audit history, and rollback where practical.

Do not create a generic “settings” JSON bucket for everything without a schema, validation, ownership, and migration plan.

---

## 24. Integrations and plugins

Build a maintainable integration registry for:

- Payment gateways and billing systems.
- AI model providers/gateways.
- Email/SMS/push delivery.
- Product analytics and event pipelines.
- Error tracking, logs, metrics, and tracing.
- Search/crawling sources for Career.
- File storage and document processing.
- Identity providers and MFA.
- Workflow/scheduler services.

For each integration show:

- Purpose, owner, affected products, connection status, last success, error rate, and health.
- Credential status without ever displaying the secret.
- Required permissions/scopes and data shared.
- Webhook/API health and last event.
- Test connection action with safe behavior.
- Rotation/revocation and audit history.
- Environment separation and sandbox/live state.

Prefer adapters with stable interfaces so a provider can be replaced without rewriting the product.

---

## 25. Product and ecosystem notifications/communication campaigns

Support controlled campaigns for email, in-app notifications, and other legally/technically supported channels.

- Templates with Arabic/English variants.
- User segments and exclusions.
- Consent and unsubscribe checks.
- Preview and test send.
- Scheduling, quiet hours, frequency caps, and rate limits.
- Campaign approval and sender identity.
- Delivery, bounce, complaint, open/click where measurable and lawful, and conversion reports.
- Idempotency and suppression of duplicate sends.
- Transactional notifications (receipts, security, account actions) separated from marketing messages.

The AI may draft and personalize copy using allowed user context, but must not expose private user data in bulk messages or bypass consent.

---

## 26. Search, global command palette, and operational ergonomics

A global admin search should find authorized records across products without leaking the existence of restricted records. Support:

- Users, products/content, courses, simulations, bundles, jobs, companies, services, projects, payments, coupons, reports, and incidents.
- Filters by product, status, date, ID, source, and owner.
- Saved searches and recent records.
- Command palette for permitted navigation and common actions.
- Keyboard shortcuts with discoverable help.

Every result must apply server-side permissions and avoid revealing hidden fields in snippets/autocomplete.

---

## 27. Reliability, backups, disaster recovery, and operations

- Automated database and object-storage backups.
- Encrypted backups and separate access control.
- Defined recovery point objective (RPO) and recovery time objective (RTO) with the owner/engineering team.
- Periodic restore tests; a backup is not proven until restoration is tested.
- Replication/HA strategy appropriate to current scale and budget.
- Queue persistence and retry/dead-letter visibility.
- Runbooks for payment outage, database failure, compromised credentials, bad deployment, scraper overload, and AI provider outage.
- Graceful degradation: the core product must remain usable if analytics, AI, or reporting is unavailable.
- Feature-specific kill switches and safe rollback.
- Documented maintenance mode and customer communication process.

---

## 28. Performance, capacity, and cost governance

- Establish current baselines before optimizing.
- Define latency/error/availability objectives for critical admin and user journeys.
- Load-test user search, transaction lists, analytics, report generation, course publishing, and job ingestion.
- Use indexes, caching, pagination, queue workers, batching, and incremental aggregation appropriately.
- Set resource limits for crawlers, AI tasks, exports, and background jobs.
- Monitor database growth, log volume, object storage, event retention, model token usage, and email costs.
- Show AI/model spend by product, agent, user/admin, and task.
- Add budgets and warning/stop thresholds.

Do not trade correctness or security for a faster-looking dashboard.

---

## 29. Testing strategy and definition of done

A feature is not done until it has been implemented, integrated, permission-tested, failure-tested, and documented.

### 29.1 Required test layers

- Unit tests for business logic, validation, permissions, calculations, and state transitions.
- API/contract tests for admin and product adapters.
- Integration tests for database, queues, webhooks, payment sandbox, AI gateway mocks, and notifications.
- End-to-end tests for important user and admin workflows.
- Security tests for auth, authorization, IDOR, CSRF, XSS, SSRF, injection, upload handling, and export boundaries.
- Load/performance tests for large datasets and concurrent operations.
- Migration tests and backup/restore verification.
- Accessibility and localization/RTL checks.
- AI evaluation tests for tool permissions, prompt injection, generated content quality, and unsafe actions.
- Scraper fixture tests for changed HTML, duplicate jobs, missing direct-apply URLs, redirects, and rate-limit behavior.

### 29.2 Acceptance checklist for every admin action

- UI control is visible only to the correct role (usability layer).
- Backend checks authorization again (security layer).
- Input is validated and business rules enforced.
- Action is scoped to the selected product/environment/records.
- Preview and confirmation exist where required.
- Sensitive action requires step-up/approval where policy says so.
- Operation is idempotent or safely retryable.
- Audit record is written.
- Success is verified from source of truth.
- Failure is visible, recoverable, and does not leave partial inconsistent state.
- Notification/report is emitted where appropriate.
- Tests cover success, failure, permission denial, and boundary conditions.

### 29.3 Final definition of done

- Real integrations, not mocks.
- No broken existing product workflows.
- No critical/high unresolved security issue without explicit owner acceptance and mitigation.
- No known critical broken route or checkout regression.
- Tests pass in CI and staging.
- Monitoring and rollback are ready.
- Arabic/English, RTL/LTR, dark/light modes work.
- Documentation, permission matrix, data contracts, and runbooks are complete.
- Owner receives a clear implementation report with remaining gaps and decisions.

---

## 30. Suggested implementation phases

The complete vision is large. Implement it in controlled phases so security and core data integrity are established before automation and AI actions are expanded.

### Phase 0 — Discovery and risk baseline

Deliverables: product inventory, architecture map, design-token extraction, data/API map, current payment journey map, security/permissions audit, product-specific capability matrix, repo evaluation, and approved implementation plan.

### Phase 1 — Secure admin foundation

- Admin host/authentication/MFA/session management.
- Shared shell, product switcher, branding, Arabic/English, dark/light.
- Permission catalogue, custom roles, scopes, server-side authorization.
- Audit log, settings registry, secret management integration.
- Basic global dashboard and notification inbox.

### Phase 2 — Product adapters and core operations

- Connect each applicable product to real users/content/data.
- Product-aware user detail and management.
- CMS/landing-page management.
- Product workspaces and module registry.
- Real search, tables, filters, and product analytics foundation.

### Phase 3 — Commercial and payment control plane

- Plans/pricing/entitlements.
- Coupons/vouchers.
- Checkout funnel and `E/C/F/K/...` attribution.
- Transactions, billing, invoices, refunds, webhooks, reconciliation.
- Secure tokenized saved-card behavior and payment tests.

### Phase 4 — Analytics, segmentation, retention, reports

- Event taxonomy and data pipeline.
- Product analytics and cross-product views.
- Segmentation, cohorts, churn risk, win-back workflow.
- Report builder, exports, approval and scheduling.

### Phase 5 — AI assistants and product agents

- Model gateway/API configuration and cost control.
- AI chat foundation, scoped tools, audit and evaluations.
- Education course generation and trend engine.
- Career agent and job-source operations support.
- Freelancing agent.
- Kids agent and safety constraints.
- Communities agent if applicable.

### Phase 6 — Testing, observability, security mentor

- Synthetic monitoring, bug center, error tracking, logs/metrics/traces.
- Security detection and incident center.
- Scheduled mentor agent with read-only scope initially.
- Alert routing, runbooks, incident review.

### Phase 7 — Optimization and governance

- Performance/load tuning.
- Backup/restore drills.
- Advanced automation and safe auto-remediation.
- AI evaluation and model cost optimization.
- Permission reviews, data retention, and operational maturity.

Phases may overlap only when dependencies and risks are documented. Do not begin high-risk automation before the security, audit, and approval foundation exists.

---

## 31. Recommended open-source repositories and research candidates

These are **examples to investigate**, not a mandatory stack and not endorsements of production readiness. The implementation team must compare each candidate with USAM’s actual stack, scale, team skills, deployment budget, security posture, supported version, maintenance, and license before adoption. Prefer using a focused library/service over importing a large platform.

### 31.1 Identity, authorization, and feature control

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [Keycloak](https://github.com/keycloak/keycloak) | Identity, SSO/OIDC/SAML, user federation, authentication and authorization foundation. | Apache-2.0; verify integration fit, operational complexity, MFA configuration, account recovery, and upgrade process. |
| [Casbin](https://github.com/casbin/casbin) | Application-level authorization policies including RBAC/ABAC models. | Check language adapter and policy model fit; enforce decisions in backend services. |
| [OpenFGA](https://github.com/openfga) | Fine-grained relationship-based authorization for users, teams, products, and resource ownership. | Evaluate model complexity, latency, consistency, and operational overhead before using it across all products. |
| [Unleash](https://github.com/Unleash/unleash) | Feature flags, gradual rollout, product/environment-specific feature activation. | Inspect current license and which access-control/segmentation features are available in the chosen edition; do not assume every enterprise feature is open-source. |

### 31.2 AI agents, model routing, and workflow orchestration

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [LiteLLM](https://github.com/BerriAI/litellm) | API/model gateway abstraction, model routing, cost tracking, provider failover and logging. | Verify license and feature boundaries for the exact release/edition; secure keys, gateway admin, logging, and network access. |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Stateful agent workflows, tool orchestration, human approval pauses, and long-running tasks. | A framework, not a finished secure admin agent; implement strict tool policies and state persistence. |
| [Temporal](https://github.com/temporalio/temporal) | Durable workflows for course generation, exports, scheduled jobs, retries, approvals, and multi-step operations. | MIT-licensed server; evaluate infrastructure cost and whether the current stack needs a durable workflow engine. |
| [n8n](https://github.com/n8n-io/n8n) | Workflow/automation prototyping and integration orchestration. | Source available under Sustainable Use License and Enterprise License, not OSI open source in the usual sense; carefully review licensing and user-facing embedding/hosting terms. |

### 31.3 Product analytics, dashboards, and reporting

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [Umami](https://github.com/umami-software/umami) | Privacy-focused website/product analytics and campaign/conversion measurement. | MIT license; check event model and whether it covers the required product analytics. It will not replace business-specific transactional analytics. |
| [Metabase](https://github.com/metabase/metabase) | Internal BI, SQL analytics, saved questions, and operational reporting. | Open Source edition is AGPL; embedding and commercial use conditions must be reviewed. Do not expose unrestricted raw SQL to ordinary admins. |
| [Grafana](https://github.com/grafana/grafana) | Operational dashboards for metrics/logs and service health. | AGPL; useful for internal observability, not necessarily the branded business admin UI itself. |
| [OpenTelemetry Collector](https://github.com/open-telemetry/opentelemetry-collector) | Vendor-neutral telemetry collection for logs, metrics, and traces. | Evaluate exporters, sensitive-data filtering, resource consumption, and retention destination. |

### 31.4 Error monitoring, uptime, and security

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [Sentry self-hosted](https://github.com/getsentry/self-hosted) | Error tracking and debugging workflows. | Self-hosted deployment has substantial operational dependencies; review the current Sentry licensing/edition boundary and maintenance requirements. |
| [GlitchTip](https://github.com/glitchtip/glitchtip) | Self-hosted Sentry-compatible error tracking as a lighter alternative. | Verify current project status, supported SDKs, license, and production deployment needs. |
| [Prometheus](https://github.com/prometheus/prometheus) | Metrics collection, alerting rules, and time-series monitoring. | Use with an alert manager and well-defined retention/resource limits. |
| [Trivy](https://github.com/aquasecurity/trivy) | Scan containers, filesystems, dependencies, IaC, secrets, and SBOMs. | Apache-2.0; integrate into CI and scheduled scans; triage findings rather than treating all as equal severity. |
| [OWASP ZAP](https://github.com/zaproxy/zaproxy) | Automated web application security testing. | Use only against owned/authorized staging or production targets with safe configurations. |
| [Semgrep](https://github.com/semgrep/semgrep) | Static code analysis and security rules. | Check edition, rule licensing, data handling, and language coverage for the exact deployment. |

### 31.5 Testing and crawling

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [Playwright](https://github.com/microsoft/playwright) | Browser automation, E2E tests, synthetic user journeys, screenshots, cross-browser checks. | Apache-2.0; use dedicated test accounts and never submit real payments/applications in synthetic runs. |
| [Scrapy](https://github.com/scrapy/scrapy) | Python crawling framework for permitted public sources and controlled data extraction. | BSD-3-Clause; build source-specific connectors, rate limits, parsers, fixtures, and compliance controls. |
| [Crawlee](https://github.com/apify/crawlee) | Node.js/TypeScript crawling and browser automation for dynamic pages. | Apache-2.0; do not use anti-bot evasion features to bypass a source’s access restrictions. Prefer official APIs/feeds and permissioned access. |

### 31.6 Education/content ecosystem

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [Open edX Platform](https://github.com/openedx/openedx-platform) | Reference architecture/features for LMS, course authoring, and learning delivery. | AGPL-3.0 and substantial deployment complexity; use as a reference unless a full platform adoption is deliberately chosen. Do not replace the current USAM Education product without an explicit migration decision. |
| [H5P](https://github.com/h5p/h5p-php-library) | Interactive learning content types and authoring/integration ideas. | GPL-3.0 for the library; inspect framework integration and licensing implications before embedding or modifying. |

### 31.7 Messaging and lifecycle campaigns

| Repository | Potential use | Evaluation notes |
|---|---|---|
| [listmonk](https://github.com/knadh/listmonk) | Self-hosted mailing-list/campaign operations. | AGPL-3.0; use only with compliant consent, suppression, unsubscribe, and sender reputation controls. |

### 31.8 How to evaluate any repository before adoption

For each selected candidate, document:

- Exact repository URL, release/tag/commit, latest release date, maintenance activity, and open security advisories.
- License and obligations for modification, SaaS/network use, embedding, distribution, and commercial operation.
- Official vs community-maintained status and supply-chain trust.
- Dependencies, container image provenance, SBOM, CVEs, permissions, and secret requirements.
- Data stored, telemetry leaving the environment, and retention controls.
- API/SDK maturity, upgrade path, integration complexity, and exit strategy.
- Resource needs and ongoing operations burden.
- Whether a small focused library or existing USAM code is safer than adopting the full project.

Do not copy code or install dependencies before reviewing license and security implications. Pin versions and verify integrity. Never ship unmaintained or abandoned code solely because it has many stars.

---

## 32. Additional requirements that are easy to miss but must be considered

The implementation team must actively look for the following gaps during discovery and either implement them or document why they do not apply:

1. **Audit trail for every important change**, including before/after values where safe, actor, source, reason, approval, correlation ID, and timestamp.
2. **Environment separation** between development, staging, and production; obvious visual indication of current environment.
3. **Feature flags and emergency kill switches** by product, environment, plan, and cohort.
4. **Versioning and rollback** for content, pricing, configuration, AI-generated courses, certificates, and scraper parsers.
5. **Data deletion propagation** through analytics projections, search indexes, files, exports, and AI stores as required by retention/privacy policy.
6. **Idempotency and race-condition protection** for payments, coupons, entitlements, course publishing, exports, and automated actions.
7. **Reconciliation jobs** for payment state, entitlements, subscriptions, and product records.
8. **Fraud/abuse monitoring** for coupon abuse, bot signups, fake jobs, fake profiles, suspicious proposals, spam, and account takeover signals.
9. **Support and dispute workflows** with internal notes, escalation, status, ownership, and customer-facing response templates.
10. **Search indexing and cache invalidation** after content, product, user, or permission updates.
11. **Email deliverability and sender-domain health**, bounce/complaint suppression, and transactional-vs-marketing separation.
12. **Localization governance** so an admin cannot publish a page with missing Arabic/English strings or broken RTL layout unnoticed.
13. **Accessibility and usability QA** for admin staff, including keyboard-only operation and contrast.
14. **Data dictionary and metric definitions** so “active user”, “revenue”, “conversion”, “completion”, and “churn” mean the same thing across reports.
15. **AI model/provider outage behavior** and a manual fallback for essential admin work.
16. **AI prompt/tool versioning** and evaluations so agent behavior is reproducible and regressions can be traced.
17. **Job-source compliance and direct-apply link verification** as a release gate for Career.
18. **Company identity resolution** to avoid duplicated employers across scraping and signups.
19. **Parent/guardian access and child safety review** for Kids.
20. **Marketplace legal/financial boundaries** for Freelancing, especially escrow, refunds, commissions, and payouts.
21. **Certificate verification and revocation**, not just PDF generation.
22. **Operational maintenance windows** and suppression of expected deployment alerts.
23. **Backups plus tested restores**, not just backup-job success.
24. **Disaster recovery and incident runbooks** with real ownership.
25. **Secrets rotation and API key inventory**, including the ability to revoke compromised credentials quickly.
26. **Admin staff offboarding** to remove active sessions, tokens, roles, and pending approvals.
27. **User consent, communication frequency limits, and opt-out synchronization** across campaigns.
28. **Analytics privacy**: avoid collecting private text, full CVs, card data, or identifiable child data in generic events.
29. **Accessibility of generated AI content** and human review before publication.
30. **Safe deletion and archival policies** for courses, jobs, services, projects, users, transactions, and community content.
31. **Public status page or internal service health view**, according to the owner’s communication preference.
32. **Third-party dependency outage handling** so one integration does not take down the whole product.
33. **Data import and migration tools** with validation, dry-run, duplicate detection, and error report.
34. **Admin action history and undo** for reversible actions; destructive actions need recovery plans.
35. **Rate limits and quotas** for APIs, exports, crawlers, AI tools, reports, and messaging.
36. **Legal review of terms, privacy, data residency, marketing, child protection, payment processing, and scraping sources** before production activation.

---

## 33. Required matrices and deliverables

The implementation team must maintain these matrices throughout delivery.

### 33.1 Product-to-module matrix

| Module | Global | Education | Career | Freelancing | Kids | Communities |
|---|---:|---:|---:|---:|---:|---:|
| Admin identity/MFA | Required | Required | Required | Required | Required | Required if present |
| Custom roles/permissions | Required | Scoped | Scoped | Scoped | Stricter scope | Group scope |
| User directory | Required | Learners | Candidates/companies | Buyers/freelancers | Guardians/children with restrictions | Members |
| CMS/landing pages | Shared framework | Product content | Product content | Product content | Parent/child content | Group content if public |
| Pricing/entitlements | Shared framework | If monetized | If monetized | If monetized | If monetized | If monetized |
| Payment/billing | Shared operations | E attribution | C attribution | F attribution | K attribution | CM attribution |
| Analytics/reports | Ecosystem | Learning | Career/jobs | Marketplace | Privacy-safe learning/safety | Engagement/moderation |
| AI chat/agent | Ecosystem agent | Education agent | Career agent | Freelancing agent | Kids-safe admin agent | Community agent if present |
| Testing/bugs | Shared engine | Product tests | Product tests | Product tests | Safety + product tests | Product tests |
| Notifications | Shared inbox | Course/learning | Jobs/scraping | Projects/disputes | Parent/safety | Moderation |
| Security monitoring | Required | Product signals | Scraper/candidate/company | Marketplace signals | Child data access | Abuse/moderation |

Treat this as a baseline; the discovery phase must adapt it to the actual modules and product behavior.

### 33.2 Action/permission matrix

For every resource, define actions and scope. Example:

| Resource | View | Create | Edit | Publish | Delete | Export | Approve | Sensitive action |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| User | Scoped | — | Scoped | — | Restricted | Separate permission | Optional | Account closure/merge |
| Course | Scoped | Yes | Yes | Separate | Archive/delete split | Optional | Separate | Bulk publish/delete |
| Job source | Scoped | Yes | Yes | N/A | Restricted | Run-log export | Separate | Start/stop bulk crawl |
| Transaction | Scoped | — | No direct edit | N/A | No | Separate | Separate | Refund/adjustment |
| Coupon | Scoped | Yes | Yes | Activate | Revoke/archive | Separate | Optional | Bulk batch activation |
| Role/permission | View | Yes | Yes | N/A | Restricted | Audit export | Second approver | Privilege escalation |
| Report/export | Scoped | Yes | Yes | N/A | Expire | Separate | Required if sensitive | Bulk PII export |

### 33.3 Integration inventory

For every external/internal integration record its owner, use case, product scope, credentials location, permission scope, data transmitted, event/webhook contracts, rate limit, failure behavior, monitoring, and exit strategy.

---

## 34. Final instruction: think beyond the literal checklist

Do not treat this document as a list of UI screens to reproduce. Treat it as a product and systems-design assignment.

Before implementation, think through the complete real-world lifecycle of every entity and operation:

- How is it created?
- Who owns it?
- Who can see it?
- Who can change it?
- What validates it?
- What happens when it fails?
- What happens when it is duplicated?
- What happens when it is deleted or archived?
- What data does it create?
- What events should it emit?
- What should analytics measure?
- What should the AI be allowed to do with it?
- What must be audited?
- What should trigger a notification?
- How do we test it?
- How do we recover it?
- What happens if the product, database, gateway, AI provider, or third-party integration is unavailable?

**Inspect the actual product and code, challenge this specification where implementation evidence requires it, and add missing requirements that materially improve security, reliability, usability, product operations, or commercial performance.** Do not silently omit a requirement because it is difficult. Do not invent functionality where there is no supporting product logic. Separate confirmed facts, proposed capabilities, assumptions, and owner decisions.

When more than one implementation path is valid, present the options, trade-offs, cost/complexity, security impact, and recommended path. Ask the owner only for decisions that cannot be safely derived from the codebase, the existing product, or an approved business rule. For sensitive actions, default to the safer option.

The final result must be a **real, integrated, secure USAM Super Admin Control Plane**, not a visual mockup: one control experience, product-specific intelligence, complete operational visibility, permission-driven control, safe AI agents, reliable payment tracking, meaningful analytics, and continuous technical/security monitoring — all consistent with the USAM product identity.

---

## 35. Public references used to establish the initial product scope

The following public USAM pages were reviewed to establish the starting product map and public positioning. They do not replace authenticated product inspection or source-code review:

- <https://usamif.com/> — public ecosystem homepage and product descriptions.
- <https://usamif.com/ecosystem> — connected ecosystem and four product destinations.
- <https://usamif.com/guide> — Education, Career, Freelancing, and Kids capability summaries.
- <https://usamif.com/about> — mission, product categories, and technology positioning.
- <https://usamif.com/pricing> — product-level pricing destination model.
- <https://usamif.com/payments> — product directory, payment/currency guidance, and current destination links.
- <https://usamif.com/faq> — account/product boundary guidance.
- <https://usamif.com/trust> — privacy, AI, and child-safety positioning.

**Important:** Public content can change. Re-verify domains, routes, wording, and product functionality during the discovery phase. Authenticated product behavior and repositories are the source of truth for implementation.
