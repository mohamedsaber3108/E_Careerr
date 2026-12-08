# 0006. WebAuthn security keys as a second factor for the Django admin

Date: 2026-12-07. Status: proposed, waiting for the owner. Checklist row: M20.3b (passkeys/WebAuthn part).
Spec: master spec section 20.3.

## Situation

Staff sign in to `/admin/` with password and a TOTP code (`apps/accounts/mfa.py`). Recovery codes and the server
command `admin_break_glass` cover a lost phone. Spec 20.3 also lists security keys (passkeys) as a second-factor option.

## Check made

`pip list` in the project venv (`/home/ec2-user/venvs/ecareer`) shows none of `webauthn`, `py_webauthn`,
`django-otp-webauthn`, `fido2`. `cbor2` and `cryptography` are installed (both are needed by a WebAuthn
library) but no WebAuthn code is. Writing registration and assertion verification by hand is a security-sensitive
protocol job (CBOR, COSE keys, attestation formats, origin and RP-id checks, sign-counter rules) and is not done here.

## Options

| Option | Licence | Needs | Notes |
|---|---|---|---|
| A. `py_webauthn` (Duo Labs) | BSD-3-Clause | one new pin; `cryptography`, `cbor2`, `pyOpenSSL` are present | Small, only the protocol. We write the Django views, the credential table and the admin sign-in page. Fits the current `StaffMFA` model and the session flag `staff_mfa`. |
| B. `fido2` (Yubico) | BSD-2-Clause (also Apache-2.0 and MPL-2.0 offered) | one new pin; `cryptography` present | Maintained by the key vendor, server and client parts. Slightly larger API than A. |
| C. `django-otp-webauthn` | BSD-3-Clause | `django-otp` plus its own migrations, templates and sign-in flow | Replaces our MFA flow with django-otp. Large change to a flow that is tested and audited. Not recommended. |
| D. Do not add keys; keep TOTP, recovery codes and break-glass | n/a | nothing | No new dependency. Phishing-resistant keys are not offered. |

## Recommendation

Option A (`py_webauthn`) as an optional extra factor next to TOTP, never a replacement, with:
the newest release older than 7 days at the time of adoption (project rule), no npm package (server side plus
the browser `navigator.credentials` API in one small script file), a `StaffWebAuthnCredential` table
(credential id, public key, sign count, name, created, last used), registration and removal on the staff member's
own security page, step-up and audit rows like TOTP. Until the owner approves, Option D stays.

## Owner approval needed

1. Add one runtime dependency (Option A or B), pinned exactly, checked with `pip audit` and one test run.
2. Confirm the production origin and RP id (the admin host name), because a key is bound to it.
3. Confirm that staff may register more than one key (recommended: yes, two, so a lost key is not a lockout).

## Status

M20.3b passkeys/WebAuthn: **Not done, owner decision**. No dependency was added.
