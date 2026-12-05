# Staff two-step sign-in: deploy notes (PR 79)

## Before the deploy
- `FIELD_ENCRYPTION_KEY` must be a valid key (production will not start without it).
- Optional but recommended: set `MFA_PEPPER` (a long random string) in the server environment BEFORE any staff enrols, and never change it. Recovery-code hashes depend on it. If it is empty, `SECRET_KEY` is used, and changing `SECRET_KEY` then kills every recovery code.
- `ADMIN_MFA_REQUIRED` is true in production by default. Emergency off switch: `ADMIN_MFA_REQUIRED=false`, then restart the app.

## Right after `migrate` (required step)
Every staff account enrols once, Super Admin first (see the enrolment how-to in `audit/PHASE_01_REPORT.md` once PR 80 is in, or the short version here):
1. Sign in at `/login`, open `/admin/console` (or any admin page). The dialog "Set up two-step sign-in" opens.
2. Add the setup key in an authenticator app, type the 6-digit code, press "Confirm and turn on".
3. Save the 8 recovery codes (Copy or Download). Each works once.
Until a staff account has done this, every admin API, the Django admin and `/api/docs/` refuse it (`mfa_enroll_required`). The account owner gets an e-mail when enrolment starts and when it is confirmed. If the e-mail was not expected, reset that account (below) and change its password.

## Doors the gate covers
Admin APIs (`IsAdminRole`, `HasAdminPermission`), every former `IsAdminUser` view (accounts and intelligence), `accounts.permissions.IsAdmin`, the Rashid config PATCH, the e-mail preview page and the Django admin (after the password, a code is asked on the admin sign-in page; the proof lasts 8 hours in the session). `tests_mfa_hardening.py` fails if a new file checks `is_staff` or uses the bare `IsAdminUser` without the gate.

## Wrong codes
5 wrong codes in 10 minutes lock that user's codes for 15 minutes (sign-in, step-up and enrolment all count). Every failure and the lock are in the audit log and the user gets an e-mail. A code that was already used in the same 30 seconds is not a failure: the message says "wait for the next code".

## Lost phone or lost codes (break-glass), in this order
1. The user still has a recovery code: sign in with it. When 2 or fewer are left the app asks to make a new set (needs a fresh code). The same action is `POST /api/v1/auth/mfa/recovery-codes/`.
2. Another Super Admin: `/admin/console` > Users > the user > "Reset authenticator" (asks for a reason and a fresh code). It signs the user out everywhere and e-mails them. A reset is refused when the target holds more permissions than the actor, and a superuser can only be reset by a superuser.
3. Nobody else can: on the server, as the app user: `python manage.py reset_staff_mfa --email <address> --reason "<why>"`. It does the same as step 2 and writes an audit row with actor `cli`.
4. Everything is locked and the server is the only way in: set `ADMIN_MFA_REQUIRED=false`, restart, sign in, enrol again, set it back to true, restart.

## Notes
- Step-up (the 10-minute window after a code) belongs to the user's device, not to one browser session: any session of that user inherits it.
- Role grants: nobody can give a role that holds a permission they do not hold themselves.
