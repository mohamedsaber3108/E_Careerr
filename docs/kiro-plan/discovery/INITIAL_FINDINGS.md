# Initial findings from the planning session (static, unverified)

Read-only static pass on 5 Dec 2026, no code executed. **Verify each item in spec 00 before acting.**

| # | Finding | Evidence | Confidence | Suggested severity |
|---|---|---|---|---|
| F1 | JWT access and refresh tokens are stored in `localStorage` (XSS can steal them) | `frontend/src/services/client.ts` lines ~8–24 | high | medium |
| F2 | No staff MFA found (no otp / two_factor / mfa code) | grep over `backend/apps` | medium | high for admin |
| F3 | 33 frontend API calls did not match backend routes in a regex pass — most are DRF router `@action`s the parser could not expand (`employer/*`, `profile/profile/*`), but each needs checking | `.audit/raw/frontend-calls-unmatched.json` | low | to verify |
| F4 | ~680 backend routes; about half had permission classes the static parser could not resolve | `.audit/raw/backend-routes.csv` | low | to verify in authz matrix |
| F5 | AlexBank live payment path deliberately raises `AlexBankNotImplemented` until the bank spec is wired | `payments/providers/alexbank_provider.py`, `backend/docs/ALEXBANK_INTEGRATION_CHECKLIST.md` | high | blocker for revenue |
| F6 | `AdminDashboard.tsx` is ~2,000 lines in one file | file length | high | maintainability |
| F7 | Rashid returns a fixed fallback when no model key exists | `apps/rashid/service.py` `_get_fallback_response` | high | product gap |
| F8 | JobSpy wrapper returns LinkedIn/Indeed/Bayt URLs; must stay discovery-only | `scraper/regional/jobspy_wrapper.py` | medium | high if those URLs reach Apply |
| F9 | Local dev DB (`db.sqlite3`) has 42 jobs, 41 `direct_verified` — production numbers unknown | sqlite read | high | info |
| F10 | `backend/README.md` is empty; ~150 overlapping status docs in repo root and `archive/` | file listing | high | low |
| F11 | Uncommitted change in `frontend/e2e/mobile-and-rtl.spec.ts` at planning time | `git status` | high | info — commit or stash before starting |
| F12 | Individual (candidate) entitlements are not implemented; `seed_packages.py` notes them as "future" | `payments/management/commands/seed_packages.py` | high | blocks paid candidate plans |
