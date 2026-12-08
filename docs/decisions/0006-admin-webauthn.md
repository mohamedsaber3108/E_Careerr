# 0006. WebAuthn security keys as a second factor for the Django admin

Date: 2026-12-08 (first written 2026-12-07). Status: **accepted, owner approved 2026-12-08**. Checklist row: M20.3b (passkeys/WebAuthn part).
Spec: master spec section 20.3.

## Situation

Staff sign in to `/admin/` with password and a TOTP code (`apps/accounts/mfa.py`). Recovery codes and the server
command `admin_break_glass` cover a lost phone. Spec 20.3 also lists security keys (passkeys) as a second-factor option.

## Options considered

| Option | Licence | Notes |
|---|---|---|
| A. `webauthn` (py_webauthn, Duo Labs) | BSD-3-Clause | Small, protocol only. We write the views, the key table and the sign-in step. Fits `StaffMFA` and the session flag `staff_mfa`. |
| B. `fido2` (Yubico) | BSD-2-Clause | Larger API. |
| C. `django-otp-webauthn` | BSD-3-Clause | Replaces our MFA flow with django-otp. Too large a change to a tested flow. |
| D. No keys | n/a | Phishing-resistant keys not offered. |

## Decision

Option A. The owner approved a security key or passkey as an **optional** second factor next to the TOTP code
(TOTP, recovery codes and break-glass stay). Never a replacement.

- Package: `webauthn==3.0.1`, pinned exactly in `backend/requirements.txt`. Published 2026-09-25 (more than 7 days old,
  the newest release at the time of writing; the project rule is a release older than 7 days). PyPI lists no
  vulnerabilities for it. Licence BSD-3-Clause (PyPI licence expression).
- Python: `Requires-Python >=3.10`, so it installs on the server's Python 3.10 and on 3.12 (dev, CI).
- Its dependencies: `pyasn1>=0.6.2`, `pyasn1-modules>=0.4.2`, `cbor2>=6.1.2`, `cryptography>=49.0.0`,
  `pyOpenSSL>=26.3.0`. The project already pins `cryptography==51.0.1`. The three others are new transitive packages.
  The dev venv at `/home/ec2-user/venvs/ecareer` is older (cryptography 42, pyOpenSSL 25.1) and must be brought to the
  `requirements.txt` versions before the real library can load there. Run `pip audit` after the install.
- Data: table `accounts_staff_security_key` (credential id, public key, sign count, transports, name, created, last
  used). Only the public key is stored. Credential material is never logged or audited.
- Relying party: `ADMIN_WEBAUTHN_RP_ID` and `ADMIN_WEBAUTHN_ORIGIN` settings. When empty, the host of the request is
  used (the host header is already limited by `ALLOWED_HOSTS`). A key is bound to that host name: set both values to
  the production admin host before staff enrol, because a later change makes every key unusable.
- Limits: up to 5 keys per person. Keys can only be added after the authenticator app is set up. A staff member can
  remove their own keys. A Super Admin can remove any staff key with a written reason. Every add, sign-in (allowed or
  refused) and removal writes an audit row (`mfa.webauthn_enrol`, `mfa.webauthn_login`, `mfa.webauthn_remove`) and
  the owner of the account gets an e-mail on add and removal.
- Sign counter: a counter that does not go up is refused (keys that always report 0, such as many passkeys, stay valid).
- Step-up for sensitive actions still asks for the authenticator code.

## Status

M20.3b passkeys/WebAuthn: **built** (tests in `apps/accounts/tests_webauthn_admin.py`). Tests replace the four
`lib_*` functions of `apps/accounts/webauthn_admin.py` with fakes. A run against the real package needs the install above
and a browser or a virtual authenticator.
