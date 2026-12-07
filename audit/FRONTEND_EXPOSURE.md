# Frontend exposure audit (AUDIT 12.11), 2026-12-06

Checked on branch `ecareer/p10-tracking-security`. Build: `NODE_OPTIONS=--max-old-space-size=2048 npx vite build` (28 to 45 s, dist 8.2 MB).
Scan: `node frontend/scripts/scan-dist.mjs dist` (new; also run by `frontend/src/test/distExposure.test.ts` whenever a build exists). Result: `dist scan clean`.

## 1. What the production build ships
| Check | Result |
|---|---|
| Source maps | `build.sourcemap: false` in `frontend/vite.config.ts`. 0 `.map` files in dist, no `sourceMappingURL` comment. `deploy/nginx.conf` now also answers 404 for any `*.map` (fix, in case one is copied in). |
| Key and secret patterns | None found: AWS access key, `sk-` style, Stripe live, private key block, Google key, GitHub and Slack tokens, JWT, server env names (SECRET_KEY, DATABASE_URL, REDIS_URL, TYPESENSE_API_KEY, SENTRY_DSN, BEDROCK, FIELD_ENCRYPTION_KEY and others). |
| Env variables the code reads | `VITE_API_URL`, `VITE_WS_URL`, `VITE_AUTH_COOKIE_MODE`, `VITE_RASHEED_3D` (all meant to be public; none is a secret). No `.env*` file is committed. No `VITE_` name text remains in the bundle (Vite inlines the values). |
| Dev API address in the bundle | **Found and fixed.** The bundle contained `http://localhost:8000` as the API default (`services/client.ts`, `use-auth.tsx`, `ApiDocs.tsx`, `RashidChat.tsx`), and no deploy file sets `VITE_API_URL`, so a production build made without it would call localhost. Also `VITE_API_URL` meant an origin in `client.ts` but a full `/api/v1` base in the two Rashid files, so setting it broke Rashid. Now one helper, `frontend/src/lib/api-base.ts`: `VITE_API_URL` is always an origin; unset means localhost in development and the page's own origin in a production build (nginx forwards `/api/`). Test: `src/lib/__tests__/api-base.test.ts`. |
| Remaining local text | `ws://localhost:8000` in `RashidChat.tsx` is used only when the page itself runs on `localhost`. Harmless. The scan rule matches `http(s)://localhost:<port>` only. |

## 2. Sign-in tokens and browser storage
- **Cookie mode status (spec 09 task 3):** built, **off by default**. Backend flag `AUTH_COOKIE_MODE` (env, default False, `backend/config/settings/base.py` line 220; cookies `ecareer_access` and `ecareer_refresh`, `AUTH_COOKIE_SECURE` default True, SameSite Lax, `AUTH_COOKIE_DOMAIN` unset). Frontend flag `VITE_AUTH_COOKIE_MODE=true` (build time). Both must be switched together. While off, the access and refresh tokens are in `localStorage` (`usam_access`, `usam_refresh`), readable by any script that runs on the page. Turning it on waits for the owner (production domain and CORS origins, open decision).
- **Nothing else sensitive is stored.** Every `localStorage` write in `frontend/src`: tokens above; `usam_session` (cookie-mode marker "1"); language and theme; `usam_onboarding_complete`, `usam_tour_done`, `usam-guide-seen`, onboarding flags, sidebar state, cookie-banner seen flag; and three per-person items: `usam-recent-searches` (last 5 search texts), `usam_job_prefs` (track, mode, location from onboarding), `admin-users-saved-views` (staff filters, may hold an email search). No `sessionStorage`, IndexedDB or persisted store. No extension token or other token is written. The CSRF token stays in memory.
- **Found and fixed:** the three per-person items survived sign-out, so the next person on a shared computer could see them. `clearTokens()` (called on sign-out and failed refresh) now removes them (`PRIVATE_BROWSER_KEYS` in `services/client.ts`). Test: `src/services/__tests__/storageOnSignOut.test.ts`.
- **Gap:** `deploy/nginx.conf` sets HSTS, frame, nosniff and referrer headers but no `Content-Security-Policy` for the static site (the Django CSP middleware covers API responses only). With tokens in `localStorage` a CSP is the main defence against injected scripts. Needs the owner's decision on allowed hosts.

## 3. Debug panels and dev routes
- `import.meta.env.DEV` or `NODE_ENV` gates: `i18n.ts` (`debug: DEV`) and `ErrorBoundary.tsx` (error stack only when `NODE_ENV === 'development'`). Both are compiled out of a production build.
- No dev, debug, test or sandbox route in `App.tsx`. No query devtools (the scan checks for `ReactQueryDevtools`). `console.log` appears only in `RashidChat.tsx` (3 calls); it logs no tokens.

## 4. Client-only role checks and the server rule behind them
The browser hides pages by role (`RequireAdmin`: role admin; `RequireEmployer`: employer or admin; `/admin/console` is open to any signed-in user and the module list comes from `/admin-api/me/`). Hiding is not security, so every API those pages call was checked on the server and by test (`backend/apps/core/tests_frontend_exposure.py`, 35 cases: visitor 401/403, job seeker and employer 403 on staff APIs; visitor and job seeker refused on employer APIs). All pass.

| Page group | API the page calls | Server rule (class) |
|---|---|---|
| `/admin` AdminDashboard | `/admin-api/users/`, `companies/`, `plans/`, `subscriptions/`, `ai-costs/`, `rashid/stats/`, `notifications/stats/`, `notifications/broadcast/` | `IsAdminRole` (permission code from `rbac.MODULE_PERMISSIONS`) |
| `/admin/console` modules | `/admin-api/*` | `rbac.HasAdminPermission(code)` plus staff two-step sign-in (`IsStaffMFA` patterns); `/admin-api/me/` uses `IsStaff` (403 for non-staff) |
| `/admin/finance` | `/payments/admin/overview, platforms, ai, provider-health, reconciliation, transactions` | `IsAdminRole`; `refund` also `RequiresStepUp` |
| `/admin/legal` | `/legal/admin/*` (cookie-categories, entity, jurisdictions, privacy-requests, processors, retention, versions) | `IsAdminRole` |
| `/admin/intelligence` | `/intelligence/admin/metrics, trends, market-gaps, content-opportunities` | `IsStaffMFA` |
| `/app/employer/*` dashboard, jobs, applicants, talent pools, rankings | `/employer/jobs/`, `applications/`, `talent-pools/`, `rankings/` | `IsAuthenticated` + `IsVerifiedEmployer` |
| `/app/employer/*` company, team, billing, analytics | `/employer/profile/analytics, billing, stats`, `team/` | `IsAuthenticated` + `IsEmployer` |
| `/app/employer/register` | `/employer/register/`, `companies/search/`, `companies/create/` | open to any signed-in user on purpose (this is how a person becomes an employer) |

No role check without a server rule was found.

## Changes made
`frontend/src/lib/api-base.ts` (new), `services/client.ts`, `hooks/use-auth.tsx`, `hooks/use-rashid-api.ts`, `pages/ApiDocs.tsx`, `pages/RashidChat.tsx` (two lines), `deploy/nginx.conf` (block `.map`), `frontend/scripts/scan-dist.mjs` (new), tests listed above.

## Open items for the owner
1. Decide the cookie-mode switch-over (domain, CORS), after which tokens leave `localStorage`.
2. Choose a Content-Security-Policy for the static site.
3. Set `VITE_API_URL` only if the API is on another origin than the site; leave it unset for the nginx setup.
