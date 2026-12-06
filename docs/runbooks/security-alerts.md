# Runbook: security summary alert

## How it works
`apps.monitoring.tasks.send_security_summary` runs every 6 hours when `MONITORING_SECURITY_SUMMARY_ENABLED=true` (default off). It reads the audit log for the last `MONITORING_SECURITY_SUMMARY_HOURS` hours (default 6) and raises ONE alert, category Security, only if a rule fired. Quiet windows send nothing. No rule acts on its own: nothing is blocked or suspended automatically. Containment is always a person's decision.

## Rules, thresholds and what to do

| Rule | Fires when | Severity | First action |
|---|---|---|---|
| `failed_login_ip` | 5 or more failed Django-admin sign-ins from one IP in the window (`MONITORING_SECURITY_FAILED_LOGIN_PER_IP`) | high | Check the IP in the audit log (action starts with "failed login"). If it is not a staff location, block the IP at nginx, then check that no staff password was reused elsewhere. |
| `denied_requests` | 20 or more denied (401/403) admin requests by one actor and IP (`MONITORING_SECURITY_DENIED_PER_ACTOR`) | warning | Open the actor in Users. A staff member probing screens they cannot open is usually a role mistake: fix the role. An unknown actor: suspend and reset the password. |
| `mfa_lock` | Any staff two-step device locked (5 wrong codes in 10 minutes) | high | Call the staff member. If they were not typing codes, treat the password as stolen: suspend, reset password, reset the authenticator (Users, "Reset authenticator"). |
| `mass_export` | 5 or more export requests by one actor (`MONITORING_SECURITY_EXPORTS_PER_ACTOR`) | high | Open Exports and Approvals. Reject pending ones you do not recognise. Exports above 1000 rows already need a second person. |
| `admin_role_change` | Any role grant, revoke, custom role change or authenticator reset | high | Confirm each line with the actor. An unexpected grant: revoke it, then follow "Staff account taken over" below. |
| `kill_switch` | Any change to a global switch or a per-scope override | warning (high for a global switch) | Confirm with the actor. Put the switch back if it was not planned. |

## Staff account taken over
1. Users: suspend the account (this ends its sessions).
2. Reset the authenticator and the password.
3. Review the audit log for that actor from the first strange event. Revert role changes and switch changes it made.
4. Rotate any key the account could see (AI key: Console, AI Model and API Key).
5. If another Super Admin cannot do it: on the server run the `reset_staff_mfa` management command with `--email` and `--reason` (written to the audit log as actor `cli`).

## Tuning
Raise a threshold in the server environment if a rule fires on normal work. Do not turn the whole summary off to quiet it. Change the beat time only together with `MONITORING_SECURITY_SUMMARY_HOURS` so windows do not overlap or leave gaps.

## Known gaps (not covered today)
- Failed sign-ins on the public `/auth/login/` endpoint leave no audit row, so `failed_login_ip` only sees the Django admin login. The public endpoint has a rate limit (`AuthRateThrottle`). Closing the gap needs one audit call in the accounts login view (owned by the auth work, spec 09 task 3).
- Coupon abuse: no coupon feature exists yet (spec 07).
- Unusual scraping egress: no byte counters exist per source yet. Use the scraper-overload runbook.
- Automatic containment: none by design until the owner approves a written policy.

## After the incident
Write what fired, what you found, what you changed and when. Resolve the alert with that note in Console, Alerts.
