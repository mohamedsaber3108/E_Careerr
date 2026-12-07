# Batch 5 release: new server steps

These are only the steps that are NEW in batch 5. The base sequence stays the one in `deploy/DEPLOY_RUNBOOK.md`: backup, checkout, `migrate --plan`, migrate, collectstatic, `check --deploy`, frontend build, restart, smoke, rollback. Each step below says where it slots in that sequence.

Prepared, not run. Sources: the agent branches `ecareer/p01` to `p11` (read with `git show`), `audit/NGINX_LIMITS.md` and `audit/PRIVATE_MEDIA.md` from P11, and the P06 worktree. Replace `<host>` with the site host. Server facts used below (given by the owner's operator): live nginx site file `/etc/nginx/sites-enabled/usam` (it already has `location = /openapi.yaml` returning 404 and `/ws/` proxied to `127.0.0.1:8001`); services `usam` (gunicorn on :8000), `daphne-usam` (:8001), `celery-usam`, `celery-beat-usam`; `gunicorn-usam` exists but is disabled and must stay disabled; app user `ubuntu`; venv `/var/www/usam/venv` (Python 3.10); env file `/var/www/usam/backend/.env` (names only are ever printed). No step deletes data. Every command with an output that must be read says what to expect.

Two things to know first:

- The new management commands exist only after the batch branches are merged. `python manage.py help <name>` printing usage confirms a command is present. "Unknown command" means the wrong sha is checked out: stop and check `git rev-parse HEAD`.
- Migration numbers are not final until integration (on the agent branches P01 and P03 both add a `core` 0018, P02 and P03 both add `payments` 0009 and 0010). The integrator checks the numbering. Do not read the numbers in this file (for example "core 0019") as the final plan; the real list is what `migrate --plan` prints (step 5).

## Order at a glance

| # | Step | Slots into runbook section |
|---|---|---|
| 1 | Backup now also covers `private_media` and `media` | 1. Backup |
| 2 | New environment names | 2. Env var check |
| 3 | nginx: body size, forwarded address, old public media folders, then `nginx -t` | before 3. Deploy |
| 4 | Create the private media folder | before 3. Deploy |
| 5 | Migrate plan with a stop on deletes | 3. Deploy, backend |
| 6 | Pre-restart checks (`preflight_env`, `check --deploy`) | before restart |
| 7 | Frontend build with the extension URL | 3. Deploy, frontend |
| 8 | Restart, including `celery-beat-usam` | restart |
| 9 | Read-only reports (direct apply, AI drafts, payments, media plan, event data) | after restart |
| 10 | Switches seeded by core 0019 | after migrate |
| 11 | Publish the new privacy version in the Legal admin | after restart |
| 12 | Smoke checks added by batch 5 | 5. Smoke checks |
| 13 | Rollback notes for batch 5 | 6. Rollback |

## 1. Backup also covers the private media folder

Why: from batch 5, CVs, application CV snapshots, company claim documents and student evidence are written to `PRIVATE_MEDIA_ROOT`, outside `media/`. A backup that only has `media/` loses new CVs.

Run after the `pg_dump` in runbook section 1. The first command also saves the live nginx site file outside the nginx folders (a copy left inside `sites-enabled` would be loaded by nginx as a second site); step 3 and the rollback need it.

```
sudo cp /etc/nginx/sites-enabled/usam /var/backups/usam-nginx-site-$(date +%Y%m%d-%H%M).bak
ls -l /var/backups/usam-nginx-site-*.bak | tail -1
sudo tar -czf /var/backups/usam-files-$(date +%Y%m%d-%H%M).tar.gz -C /var/www/usam media backend/private_media
ls -l /var/backups/usam-files-*.tar.gz | tail -1
```

Expected: a `.tar.gz` file listed with a size above zero. On the very first deploy `backend/private_media` does not exist yet and `tar` prints `Cannot stat`. In that case run step 4 first, then this step again, or archive `media` alone and note it.

If it fails: check free disk with `df -h /var/backups`. Do not continue to the migration without a database dump and a files archive.

## 2. New environment names

Add to the service env file (names and defaults only; never paste values into chat or logs). All are optional unless marked.

| Name | Default | Purpose |
|---|---|---|
| `PRIVATE_MEDIA_ROOT` | `<backend>/private_media` | Where private uploads are stored. Must be outside `MEDIA_ROOT` and outside anything nginx serves. Set it to `/var/www/usam/backend/private_media`. |
| `VITE_EXTENSION_INSTALL_URL` | empty | Build-time frontend variable (step 7). The store listing URL; owner supplies it once the listing is live. Empty means the frontend has no install link. |
| `MONITORING_BACKUP_MARKER_PATH` | empty | Absolute path of the file the backup job touches after each good backup. Empty shows "not configured" in system health (not red). |
| `MONITORING_BACKUP_MAX_AGE_HOURS` | 30 | Age at which the backup marker turns red. |
| `MONITORING_TLS_HOSTS` | empty (the `FRONTEND_URL` host) | Comma-separated own hosts whose TLS certificate expiry is checked. |
| `ADMIN_IDLE_TIMEOUT_MINUTES` | 30 | Staff sign-in ends after this long without an admin call. 0 turns it off. |
| `ADMIN_ABSOLUTE_TIMEOUT_HOURS` | 12 | Staff sign-in ends this long after it began. 0 turns it off. |
| `NUM_PROXIES` | 1 | Number of reverse proxies in front of Django (nginx = 1). Raise to 2 only if a CDN sits in front of nginx. Production settings also force 1. |
| `BILLING_TIME_ZONE` | `Africa/Cairo` | Zone where monthly and yearly plan allowances reset. |
| `BILLING_SELLER_NAME`, `BILLING_SELLER_TAX_ID`, `BILLING_SELLER_ADDRESS` | empty | Seller details on invoices. Empty shows "not set". Owner supplies them before payments go live. |
| `CONTACT_RETENTION_DAYS` | 365 | Days contact-form messages are kept. See the note below. |
| `INTERVIEW_AUDIO_MAX_BYTES` | 10485760 (10 MB) | Largest interview audio upload. Keep it at or below nginx `client_max_body_size`. See the note below. |
| `INTERVIEW_AUDIO_MAX_SECONDS` | 300 | Longest interview audio clip. See the note below. |
| `INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION` | true | Delete the raw audio after it is transcribed. Leave on. See the note below. |

Note for the last four rows: on the agent branches the code reads them with `getattr(settings, ...)` and a built-in default, and `backend/config/settings/base.py` had no line that reads them from the environment. The integrator is adding those reads. Before relying on a value, confirm it on the deployed sha: `grep -n "CONTACT_RETENTION_DAYS\|INTERVIEW_AUDIO" /var/www/usam/backend/config/settings/base.py`. With no match, the env value is ignored and the default applies. The defaults in the table are safe to leave.

Still unset on purpose: `PAYMENTS_ENABLED`, the `MPGS_*` names, `ALEXBANK_*`, `SENTRY_DSN`, `VITE_SENTRY_DSN`, and every mock switch. Error tracking is off while the two DSN names are unset. Optional names: `SENTRY_TRACES_SAMPLE_RATE`, `SENTRY_ERROR_SAMPLE_RATE`, `VITE_SENTRY_SAMPLE_RATE`, `GIT_SHA`.

Check (names only, exit code ignored here; read the output):

```
for v in PRIVATE_MEDIA_ROOT MONITORING_BACKUP_MARKER_PATH ADMIN_IDLE_TIMEOUT_MINUTES NUM_PROXIES BILLING_TIME_ZONE; do grep -q "^$v=" /var/www/usam/backend/.env && echo "set    $v" || echo "unset  $v (default applies)"; done
```

Expected: `set` or `unset (default applies)` for each. Neither is a failure. The only name that must be set for batch 5 is `PRIVATE_MEDIA_ROOT` if the folder is not `backend/private_media`.

## 3. nginx

All batch 5 nginx changes live in one new file, `/etc/nginx/snippets/usam-batch5.conf`. The only edit to the site file `/etc/nginx/sites-enabled/usam` is one `include` line. The site file backup from step 1 is the restore point.

**3a. Look before writing.** Both commands only read:

```
sudo grep -n "client_max_body_size\|X-Forwarded-For\|include" /etc/nginx/sites-enabled/usam /etc/nginx/nginx.conf
ls -l /etc/nginx/snippets/
```

Expected: you see whether `client_max_body_size` is already set and whether the API `location` already sends `X-Forwarded-For $proxy_add_x_forwarded_for`. If `client_max_body_size` is already set at server level in `sites-enabled/usam`, remove that first line from the snippet below (a second one at the same level makes `nginx -t` fail with "is duplicate"), and check that the existing value is `10m`. If `usam-batch5.conf` already exists, stop and read it instead of overwriting.

**3b. Create the include file** (a new file; nothing existing is changed):

```
sudo tee /etc/nginx/snippets/usam-batch5.conf > /dev/null <<'EOF'
# Batch 5. Remove the include line for this file in sites-enabled/usam to undo everything here.
# Upload cap: matches MAX_UPLOAD_SIZE_MB (10). Raise both together.
client_max_body_size 10m;
# Old public copies of private uploads answer 404. These prefix locations win over /media/.
location ^~ /media/cvs/ { return 404; }
location ^~ /media/application_cvs/ { return 404; }
location ^~ /media/company_claim_documents/ { return 404; }
location ^~ /media/student_evidence/ { return 404; }
EOF
sudo cat /etc/nginx/snippets/usam-batch5.conf
```

The private folder must never appear in an `alias` or `root`.

**3c. Include it** inside the HTTPS `server` block that serves the site (the one that has `location /ws/`). Open the site file as root in your editor (`sudo nano /etc/nginx/sites-enabled/usam`) and add one line anywhere in that server block, outside any `location`:

```
include /etc/nginx/snippets/usam-batch5.conf;
```

Order does not matter: `^~` prefix locations are chosen before the plain `/media/` prefix whatever their position. Do not add it to a port 80 redirect-only block.

**3d. Forwarded address.** DRF takes the last `X-Forwarded-For` address (`NUM_PROXIES` = 1), so the API proxy location must send `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;` and `proxy_set_header X-Forwarded-Proto $scheme;`. If 3a showed both lines in the `/api/` location (or in the location that proxies to :8000), nothing to do. If a line is missing, it cannot go in the server-level snippet: `proxy_set_header` is only inherited into a location that sets none of its own. Report it to the Lead before the deploy; the fix is one more include inside that location, a separate approved edit.

**3e. Test, then reload only if the test passes:**

```
sudo nginx -t
sudo systemctl reload nginx
```

Expected from the first command: `syntax is ok` and `test is successful`.

If `nginx -t` fails: do not reload (the running nginx keeps the old config, so visitors see no change). Remove the `include` line you added in 3c, or restore the site file (`sudo cp /var/backups/usam-nginx-site-<timestamp>.bak /etc/nginx/sites-enabled/usam`, using the file name step 1 printed), run `sudo nginx -t` again, and report the error text. The snippet file can stay; nothing loads it without the include line.

## 4. Create the private media folder

```
sudo install -d -o ubuntu -g ubuntu -m 700 /var/www/usam/backend/private_media
ls -ld /var/www/usam/backend/private_media
```

Expected: `drwx------ ... ubuntu ubuntu ... private_media`. The owner is the app user `ubuntu`, which runs `usam`, `daphne-usam` and the Celery services (confirm with `systemctl show usam celery-usam -p User`; if one differs, give that user access).

If it fails: `sudo` is missing rights or the parent folder does not exist. Create `/var/www/usam/backend` first, or stop and ask the owner.

Old files stay where they are. The code reads the private folder first and falls back to the old public path, so CVs uploaded before batch 5 still open through the authorised endpoints. The four nginx lines in step 3 keep the old public copies closed until the owner approves a move (step 9e).

## 5. Migrate with a stop on deletes

In runbook section 3 (backend), replace the plain `migrate --plan` with:

```
source /var/www/usam/venv/bin/activate
cd /var/www/usam/backend
python manage.py migrate --plan -v 2 > /tmp/batch5-plan.txt
grep -nE "Delete model|Remove field|Remove constraint|Remove index" /tmp/batch5-plan.txt
```

Expected: the `grep` prints nothing (exit code 1 for no match is the good result). The plan should list only additive operations: new tables, new columns, new indexes, `Raw Python operation` for data seeds (core 0019 flag rows, verification blocked-domain and apply-link settings).

If the `grep` prints a line: STOP. Do not run `migrate`. Send `/tmp/batch5-plan.txt` to the Lead. Nothing has changed yet, so no rollback is needed.

Then, only when the grep is empty:

```
python manage.py migrate --noinput
python manage.py collectstatic --noinput
python manage.py makemigrations --check --dry-run
```

Expected: `migrate` ends with `OK` lines and no traceback. `makemigrations --check` prints `No changes detected`.

If `migrate` fails midway: do not retry blindly. Read the error, check `python manage.py showmigrations | grep "\[ \]"` for what did not apply, and tell the Lead. Old code runs on a partly migrated schema only if the failed migration was additive; restore the dump from step 1 only after the owner decides.

## 6. Checks before the restart

```
python manage.py preflight_env
python manage.py check --deploy
```

Expected: `preflight_env` prints `OK` per required name and `PREFLIGHT OK` (or `PREFLIGHT OK with warnings` for a short `SECRET_KEY`). It exits 1 and prints `PREFLIGHT FAILED: do not restart the service.` when `SECRET_KEY`, `DATABASE_URL`, `FIELD_ENCRYPTION_KEY` or `ALLOWED_HOSTS` is missing, or a mock provider is on.

If it fails: do not restart. Set the named variables in the env file (names are printed, values never), then run it again. The running service keeps the old settings until the restart, so the site stays up.

`check --deploy` warnings are listed in `docs/go-live/PRODUCTION_CHECKLIST.md`; errors (not warnings) stop the deploy.

## 7. Frontend build with the extension URL

When the owner has the store URL, export it for the build only:

```
cd /var/www/usam/frontend
npm ci
VITE_EXTENSION_INSTALL_URL=<store listing URL> NODE_OPTIONS=--max-old-space-size=1024 npm run build
```

Without the URL, build as before; the install link is simply absent (the default is empty). The variable is read at build time: changing it later needs a new build and a new dist folder.

Expected: the build ends with `built in` and a `dist` folder. If it fails with an out-of-memory message, free disk and memory (runbook section 0, item 4) and run it again; the live `dist` symlink is not touched until you repoint it.

## 8. Restart, including beat

New scheduled tasks exist in batch 5, so the worker and the scheduler must both be restarted, not only gunicorn (`usam`). Do not start `gunicorn-usam`: it is disabled on this server and two gunicorn units would fight for the port.

```
sudo systemctl restart usam
sudo systemctl restart daphne-usam
sudo systemctl restart celery-usam
sudo systemctl restart celery-beat-usam
sudo systemctl status usam daphne-usam celery-usam celery-beat-usam --no-pager
```

Why beat: `celery-beat-usam` uses the database scheduler, which copies the static schedule in `backend/config/celery.py` into the database when beat starts. Without the restart the new tasks never run. The worker restart makes it load the new task code.

New beat tasks (each does nothing while its switch is off or `PAYMENTS_ENABLED` is off):

| Task | When | Switch |
|---|---|---|
| `apps.monitoring.tasks.beat_heartbeat` | every minute | always on (its age shows whether beat is alive) |
| `apps.monitoring.tasks.sweep_incidents` | every 10 minutes | `incident_center` |
| `apps.notifications.tasks.resume_campaign_sends` | minute 10 of every hour | `campaigns` |
| `apps.analytics.tasks.build_daily_picks` | 04:15 | `daily_picks` |
| `apps.scraper.tasks.dispatch_due_sources` | every 5 minutes | `scraper_control_center` |
| `apps.scraper.tasks.discover_source_proposals` | Monday 05:00 | `scraper_discovery` |
| `apps.scraper.tasks.sweep_stale_jobs` | 03:30 | `job_quality_sweep` |
| `apps.payments.tasks.reconcile_daily` | 03:15 | `billing_reconciliation` and `PAYMENTS_ENABLED` |
| `apps.payments.tasks.process_renewal_grace` | 04:00 | `billing_renewal_grace` and `PAYMENTS_ENABLED` |
| `apps.payments.tasks.send_renewal_reminders` | 09:00 | `billing_renewal_reminders` and `PAYMENTS_ENABLED` |

Check:

```
journalctl -u celery-beat-usam -n 30 --no-pager
python manage.py go_live_inventory --check
```

Expected: beat log shows `beat: Starting...` and no traceback; within two minutes it shows `Scheduler: Sending due task monitoring-beat-heartbeat`. `go_live_inventory --check` prints `go-live inventory OK: every surface is mapped`.

If a service does not start: `journalctl -u <unit> -n 50 --no-pager`. A message naming a variable means step 6 was skipped. If beat fails but the others run, the site works; scheduled jobs do not run until beat is fixed. If the cause is not clear in 10 minutes, use the rollback in step 13.

## 9. Read-only reports (run after the restart; none of them changes data)

Run each from `/var/www/usam/backend` with the venv active. Record the output in the deploy log.

### 9a. Direct apply gate (report; do not fail the deploy)

```
python manage.py direct_apply_gate
```

Expected: policy name, counts of visible jobs, visible jobs with Apply shown, and visible jobs without a verified direct link, then `GATE PASSED`. Under the label policy (jobs without a verified link are labelled, not hidden) the last line can be `GATE FAILED: N visible job(s) show Apply without a verified direct link` with exit code 1. That is not a deploy failure here: copy the numbers and the (up to 20) offender job ids and hosts into the deploy log and give them to the owner. Do not use `--strict` (it fails whenever any visible job lacks a link, which the label policy allows).

If the command errors with a traceback: report it. The site is not affected.

### 9b. Pending AI drafts

```
python manage.py pending_ai_drafts
```

Expected: a list of pending AI-draft requests per type and `Job summaries with no approval request yet: N`, then whether the switch `ai_content_approval` is on. With the switch on (core 0019 seeds it ON), job summaries written by AI show to visitors only after staff approve them. Existing summaries join the queue when touched; `python manage.py backfill_summary_approvals` queues them all at once (it creates approval rows only; run it only on the owner's say-so).

### 9c. Payments readiness

```
python manage.py payments_readiness
```

Expected while payments are off: `PAYMENTS_ENABLED is OFF`, then OK or MISSING per precondition (gateway credentials, https base URL, webhook secret, seller details, VAT setting, refund threshold, two staff with `finance.manage`, reconciliation, no mock switch, DEBUG off) and `N item(s) missing` with exit code 1. That exit code is expected until the owner supplies the gateway documents and credentials. It is a report, not a deploy gate. Do not set `PAYMENTS_ENABLED`.

### 9d. Event data with personal data (dry run only)

```
python manage.py scrub_event_pii
```

Expected: `DRY RUN: nothing was changed.` and counts of `EventLog` rows per event type that hold identifying keys (key names only, never values), or `No EventLog row holds identifying keys.` Do not pass `--apply`. A live scrub is an owner step that needs a fresh database backup and `--limit N --confirm-backup`.

### 9e. Private media move plan (dry run only)

```
python manage.py private_media_plan
```

Expected: per type (`cvs`, `application_cvs`, `company_claim_documents`, `student_evidence`) the count of files still under `MEDIA_ROOT` and up to 20 `source -> destination` pairs, ending with `DRY RUN ONLY`. The command has no apply option. The move itself (copy, check sizes, then remove the public copy) is a separate owner-approved task after a backup of `media/` and the database; until then step 3 keeps the old files closed.

## 10. Switches seeded by core 0019

Migration `core` 0019 (P01) adds two tables (`StaffPermissionDeny`, `StaffUiPreference`) and seeds 52 `FeatureFlag` rows with `get_or_create`: an existing row, in whatever state, is never changed. Each row is seeded in the state the code already behaves as when the row is missing, so the seed changes no behaviour.

Seeded OFF (17): `admin_saved_views`, `redirects_manager`, `staff_permission_denies`, `billing_receipt_email`, `billing_renewal_reminders`, `billing_reconciliation`, `addon_checkout`, `incident_center`, `admin_ui_preferences`, `rashid_kb_builder`, `billing_renewal_grace`, `scraper_auto_pause`, `search_trends`, `data_retention`, `daily_picks`, `issue_center`, `job_quality_sweep`.

Seeded ON (35): `admin_home_tiles`, `ai_content_approval`, `bulk_job_moderation`, `companies_directory`, `cover_letters`, `resume_builder`, `ats_score`, `career_goals`, and the live user features `ai_ranking`, `applications_tracker`, `assessments`, `candidate_search`, `career_brain`, `career_graph`, `career_report`, `coding_practice`, `cv_tailor`, `direct_apply_link`, `employer_branding`, `interview_practice_text`, `job_alerts`, `job_posts_active`, `job_search`, `match_explanation`, `match_score`, `notification_center`, `portfolio_analysis`, `profile_visibility_boost`, `salary_insights`, `saved_jobs`, `seats`, `semantic_search`, `skills_explorer`, `talent_pools`, `talent_score`.

`rashid_job_view` gets no row (no code reads that key).

Switches read by the new code that are not in core 0019 either already have a row from an earlier migration (`scraper_control_center` and `entitlements_enforced`, both OFF, from core 0016) or have no row and behave as their code default, OFF when read with `default=False` (for example `campaigns` and `scraper_discovery`; I did not find a seed for these two). Do not turn on `entitlements_enforced` or `checkout`; both wait for the owner's price approval.

Check in the admin Feature flags page, or:

```
python manage.py shell -c "from apps.core.models import FeatureFlag as F; print(F.objects.filter(is_enabled=True).count(), F.objects.filter(is_enabled=False).count())"
```

Expected: two numbers that depend on rows already there; the page lists every key above. If a key is missing, the migration did not run (step 5). If a key's state differs from the lists, it was already set by an admin; leave it.

## 11. Legal admin: publish the new privacy version

`seed_legal` skips a document that already has a version, so the corrected privacy texts do not reach the live site by themselves. Without this step the privacy page has no "Browser extension" section, and the extension store listing requires it before submission.

In the admin console, Legal module (the legal control plane):

1. Open the policy `privacy`. Create a new version (English), paste the corrected text from the repo seed (`backend/apps/legal/management/commands/seed_legal.py`, `PRIVACY_MD`). Repeat for Arabic.
2. Move each version through review and approval, then activate it. Activation needs the legal entity details; a version that still has `REQUIRES LEGAL REVIEW` markers is refused unless the owner explicitly allows it.
3. Repeat for the other changed documents listed in `audit/PRIVACY_TEXT_REVIEW.md`: `data-rights`, `subprocessors`, `payment-security`, `ai-disclosure` (English and Arabic).
4. The processor register keeps old rows (including a "Stripe, Inc." row) until an admin edits or removes them there.

Expected: `https://<host>/legal/privacy` shows the new version label and the "Browser extension" section; `python manage.py legal_readiness` lists fewer open items.

If activation is refused: the message names the unresolved markers. Those are the owner and counsel items in `audit/PRIVACY_TEXT_REVIEW.md` (controller identity, legal bases, retention periods). Do not remove the markers to get past the refusal; leave the old version active and report.

Do not use `seed_legal --activate-drafts` on this server.

## 12. Smoke checks added by batch 5

Add these to runbook section 5. Replace `<host>`.

```
curl -s -o /dev/null -w "%{http_code}\n" https://<host>/health/
curl -s -o /dev/null -w "%{http_code}\n" https://<host>/api/v1/core/plans/
curl -s -o /dev/null -w "%{http_code}\n" https://<host>/media/cvs/test.pdf
head -c 11000000 /dev/zero | curl -s -o /dev/null -w "%{http_code}\n" -X POST -H "Content-Type: application/octet-stream" --data-binary @- https://<host>/api/v1/core/contact/
```

The contact path is confirmed in code: `config/urls.py` mounts `apps.core.urls` at `api/v1/core/`, and `apps/core/urls.py` has `path('contact/', ContactView...)`, so `POST /api/v1/core/contact/`. nginx answers before Django reads the body, so no message is created.

Expected, in order: `200`, `200`, `404`, `413`. The `404` proves the old public CV folder is closed; the `413` proves nginx stops bodies over 10 MB before they reach Django (nothing is stored; the pipe sends zero bytes from memory, not a file).

Forged forwarded address must not reset the login limit:

```
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do curl -s -o /dev/null -w "%{http_code} " -X POST -H "X-Forwarded-For: 1.2.3.$i" -H "Content-Type: application/json" -d '{"email":"nobody@example.com","password":"wrong"}' https://<host>/api/v1/auth/login/; done; echo
```

Expected: `400` or `401` for the first attempts, then `429` by the 11th. If every answer stays 400 or 401, nginx is not appending the real client address (the `X-Forwarded-For` line from step 3d is missing) or `NUM_PROXIES` does not match the proxy count. Fix the nginx line as in step 3d, `sudo nginx -t`, reload, and repeat. The test uses a non-existent account and does not lock a real user.

Also check in a browser, English and Arabic, as runbook section 5 does: a signed-in candidate uploads a CV and can open it from the profile (the file lands under `private_media`, check with `sudo ls /var/www/usam/backend/private_media/cvs` showing a new dated folder); the Apply review dialog shows the install link only when `VITE_EXTENSION_INSTALL_URL` was set at build; the admin console opens with MFA; system health shows the heartbeat age and, once the marker path is set, backup freshness.

If a check fails and cannot be fixed fast: step 13.

## 13. Rollback notes for batch 5

Use runbook section 6 as the base. Batch 5 adds:

- nginx: remove the one line `include /etc/nginx/snippets/usam-batch5.conf;` from `/etc/nginx/sites-enabled/usam` (that undoes the body cap and the four 404 locations). If the site file itself is damaged, restore the backup from step 1: `sudo cp /var/backups/usam-nginx-site-<timestamp>.bak /etc/nginx/sites-enabled/usam`. Then `sudo nginx -t` and `sudo systemctl reload nginx`. The snippet file can stay on disk. Rolling back the include reopens the old public `/media/cvs/` style paths, so do it only together with the code rollback, or after the old files have been moved.
- Files: do not delete `private_media`. Old code does not read it; CVs uploaded since the deploy would not open until the new code is back. Keep the folder and the archive from step 1.
- Database: batch 5 migrations are additive, so old code runs on the new schema. Restore the dump only if data was damaged, and only after the owner decides (it overwrites data written since the backup).
- Beat: after the code rollback restart `celery-usam` and `celery-beat-usam` so the old schedule is loaded. Rows the database scheduler copied for removed tasks stay in the `django_celery_beat` tables; the old worker logs an unregistered-task error for them. Disable those rows in the admin Celery beat page instead of deleting them.
- Switches seeded by core 0019 can stay; nothing reads them in old code.
