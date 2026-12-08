# Admin break-glass access

Use when a Super Admin cannot pass the two-step sign-in (lost phone, no recovery codes left) and nobody else can fix it.
Try first: another Super Admin resets the authenticator from the admin. If nobody can, use this.

1. Log in to the server as the app user. Never run it from a shared shell.
2. Run the command with the person's e-mail, a short window and the reason:

       python manage.py admin_break_glass --email NAME@DOMAIN --minutes 30 --reason "lost phone and recovery codes"

   Only an active Super Admin account is accepted. The window is 1 to 120 minutes. A new code cancels the earlier unused one.
3. The command prints a one-time code that starts with "bg-". It is shown once and only its hash is stored.
4. Give the code to the owner of the account over a channel you trust (voice call, not chat history).
5. The person signs in with their password and types the code on the two-step page instead of an authenticator code.
   It works once, only for that account, only until the window ends. The session then counts as two-step verified.
6. After sign-in the person sets up the authenticator again (or you run `reset_staff_mfa` first so they enrol at sign-in).

What is recorded:
- Audit rows: `mfa.break_glass_issued` (actor cli), `mfa.break_glass_used`, `mfa.break_glass_failed`.
- A critical security notification on issue and on use, and an e-mail to the account owner.
- The Security centre page lists every code (account, reason, issued, expires, used, state). It never shows the code.

Afterwards: check the audit log for the sign-in, and make sure the state in the Security centre reads "Used" or "Expired".
