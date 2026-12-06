# Runbook: credential leak

Applies to any secret: AI provider key, database password, Django secret key, field encryption key, cloud keys, a staff password, a staff authenticator, a GitHub token.

## Principles
1. Rotate first, investigate second. A leaked secret is treated as used.
2. Never paste the secret into chat, tickets or commits while handling it.
3. Write the time of each step.

## Steps
1. **Identify** what leaked, where (repo history, log, screenshot, chat) and since when.
2. **Revoke or rotate** at the issuer:
   - AI key: revoke at the provider, create a new one, type it in Console, AI Model and API Key, press Test.
   - Cloud key (AWS and similar): disable it in the cloud console, create a new one, update the server environment.
   - Database password: change it in PostgreSQL, update the server environment, restart the app.
   - `SECRET_KEY`: replace it and restart. All sessions and signed links end.
   - `FIELD_ENCRYPTION_KEY`: do NOT replace it without a re-encryption plan from the owner; encrypted fields (staff authenticator secrets, stored credentials) would become unreadable. Ask the owner first.
   - Staff password or authenticator: suspend, reset password, reset authenticator (see `security-alerts.md`).
3. **Scope the damage**: audit log for the account, provider usage for the key, access logs for the window.
4. **Clean the source**: remove the secret from files. Removing it from git history is a rewrite and needs the owner. Rotation is what protects you, not the cleanup.
5. **Scan**: gitleaks runs in CI on each pull request. Run it locally on the full history after the fix.
6. **Record** what leaked, the window, the rotation time, what the key could reach, and who was told.

## Known open item
An AWS key found in old git history (SEC-16) is waiting for the owner to rotate it (see `docs/closeout/REMAINING.md`, P1).
