# Deploy runbook: PRs 79, 80, 81, 83 to the live server

Prepared, not run. Nothing here has been executed on the server. Paths follow `deploy/*.sh` (`/var/www/usam`, venv `/var/www/usam/venv`). Check the real paths and service names on the server first (`systemctl list-units 'usam*'`). Existing sheet to compare: `usam-ops-status/outputs/ecareer/DEPLOY_NOW_main.md`.

## Is it safe to deploy now?

**Technically deployable, but not go-live ready.** Reasons to wait or to go carefully:

1. PRs 79, 80, 81 and 83 must be reviewed and merged to `main` first. This runbook assumes the merged `main` sha.
2. Production will refuse to start if `FIELD_ENCRYPTION_KEY` is missing or not a valid Fernet key. Set it before restarting.
3. Staff MFA is on by default in production. Every staff account must enrol right after migrate, or they are locked out of admin APIs. Keep the break-glass below ready.
4. Server is small (1.9 GB RAM, disk about 85%, swap about 47%). The frontend build can run out of memory. Free disk first.
5. Payments stay off. Do not set `PAYMENTS_ENABLED`. The AlexBank live path is a stub.
6. Do not use `deploy/deploy.sh` as is. It pulls `development`, hides pip, migrate and build errors (`2>/dev/null ||`), and restarts only some services. Use the steps below.

## 0. Prerequisites (owner)

- Chosen merge sha `<SHA>` on `main` with CI green.
- A staff account you can log in with, and a phone with an authenticator app.
- SSH access, and a maintenance window.

## 1. Backup (do not skip)

```
cd /var/www/usam
git rev-parse HEAD > /var/www/usam/PREV_SHA.txt
cat /var/www/usam/PREV_SHA.txt
df -h /
free -m
pg_dump "$DATABASE_URL" -Fc -f /var/backups/usam-$(date +%Y%m%d-%H%M).dump
ls -l /var/backups/usam-*.dump | tail -1
readlink -f /var/www/usam/frontend/dist
```

Also take an AWS snapshot of the volume. Write down the previous sha, the dump file name and the current dist folder. If `DATABASE_URL` is not in the shell, read the connection from the service env file without printing it.

## 2. Env var check (names only)

Run this on the server. It prints which names are set, never values:

```
for v in SECRET_KEY ALLOWED_HOSTS DATABASE_URL FIELD_ENCRYPTION_KEY MFA_PEPPER ADMIN_MFA_REQUIRED ADMIN_STEPUP_MINUTES MFA_ISSUER EXPORT_ROOT EXPORT_MAX_PENDING DJANGO_ENVIRONMENT ADMIN_URL FRONTEND_URL PAYMENTS_ENABLED AWS_DEFAULT_REGION AWS_REGION; do grep -q "^$v=" /var/www/usam/backend/.env && echo "set    $v" || echo "MISSING $v"; done
```

(Adjust the env file path if the service reads another file.)

| Name | Needed | Notes |
|---|---|---|
| `FIELD_ENCRYPTION_KEY` | Required | Valid Fernet key. Production will not start without it. New. Back it up: losing it loses the stored AI key. |
| `MFA_PEPPER` | Required | Random secret for recovery code hashing. New. |
| `ADMIN_MFA_REQUIRED` | Optional | Default true in production. `false` is the break-glass only. |
| `ADMIN_STEPUP_MINUTES` | Optional | Step-up window |
| `MFA_ISSUER` | Optional | Name shown in the authenticator app |
| `EXPORT_ROOT` | Optional | Default `backend/private_exports`. Must be creatable by the app user. Not under `/var/www/usam/media`. |
| `EXPORT_MAX_PENDING` | Optional | Cap on pending exports |
| `DJANGO_ENVIRONMENT` | Recommended | Environment badge in the console |
| `SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL`, `ADMIN_URL`, `FRONTEND_URL` | Required | Existing |
| `AWS_DEFAULT_REGION`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Required for AI and voice | Bedrock legacy path, Polly, Transcribe. An instance role also works. |
| `PAYMENTS_ENABLED` | Keep unset or false | Checkout stays off |
| `MPGS_MERCHANT_ID`, `MPGS_API_PASSWORD`, `MPGS_WEBHOOK_SECRET`, `MPGS_BASE_URL`, `MPGS_API_VERSION`, `MPGS_SALE_OPERATION`, `MPGS_RETURN_URL`, `MPGS_MERCHANT_NAME` | Missing: needed only when payments go live | Owner must supply the credentials |
| `ALEXBANK_MERCHANT_ID`, `ALEXBANK_API_KEY`, `ALEXBANK_BASE_URL`, `ALEXBANK_WEBHOOK_SECRET`, `ALEXBANK_TERMINAL_ID` | Missing: needs the bank spec | Live path is a stub |
| `ALEXBANK_ALLOW_MOCK`, `PAYMENTS_USE_MOCK`, `AI_USE_MOCK`, `EMAIL_USE_MOCK` | Must NOT be set | Startup fails if any is on with DEBUG off |

The AI provider key is not an env var. A Super Admin types it in the console after deploy.

I cannot read the server, so which names are missing is unknown until you run the check above. Expected missing: `FIELD_ENCRYPTION_KEY` (unless set earlier), `MFA_PEPPER`, and the payment names.

## 3. Deploy

```
cd /var/www/usam
git fetch origin
git checkout main
git merge --ff-only origin/main
git rev-parse HEAD
```

Confirm the printed sha equals `<SHA>`.

Backend:

```
source /var/www/usam/venv/bin/activate
cd /var/www/usam/backend
pip install -r requirements.txt
python manage.py check --deploy
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

Do not add `2>/dev/null`. Stop on any error. `migrate --plan` should list only: accounts 0006, 0007; core 0010 to 0015; intelligence 0002 (if PR 83 is in). All are additive.

Create the export folder with the app user (name the real user):

```
sudo -u <app-user> mkdir -p /var/www/usam/backend/private_exports
sudo chmod 700 /var/www/usam/backend/private_exports
```

Frontend (build into a new dated folder, switch by symlink only after it succeeds):

```
cd /var/www/usam/frontend
npm ci
NODE_OPTIONS=--max-old-space-size=1024 npm run build
```

Then move the new `dist` to the dated folder and repoint the symlink the way the previous deploy did (see `DEPLOY_NOW_main.md`). Keep the old folder.

nginx (PR 81 adds a 404 for `/openapi.yaml`):

```
sudo nginx -t
sudo systemctl reload nginx
```

Restart services (names may differ, check `systemctl list-units 'usam*' 'celery*'`):

```
sudo systemctl restart usam
sudo systemctl restart daphne
sudo systemctl restart celery-usam
sudo systemctl restart celery-beat-usam
sudo systemctl status usam daphne celery-usam celery-beat-usam --no-pager
```

If `usam` fails to start, run `journalctl -u usam -n 50 --no-pager`. A message about the encryption key or a mock switch means a guard in section 2 failed.

## 4. Enrol staff MFA (right after migrate)

The Django admin at `/admin/` is the only admin. The old React console (`/admin/console`) now redirects to `/admin/`.

1. Each staff user opens `/admin/` and signs in with email and password. A staff account with no 2-step sign-in is sent to the enrolment page in the same flow: scan the QR code (or type the secret) in an authenticator app, enter the first 6-digit code, then save the recovery codes. They are shown once.
2. Later sign-ins ask for the 6-digit code (or a recovery code) after the password. Test one sign-in with a code, and one step-up action.
3. Reference: `audit/MFA_DEPLOY_NOTES.md` (in PR 79).
4. nginx: `deploy/nginx.conf` has a `location /admin/` block that proxies to Django (127.0.0.1:8000) with the same proxy headers as the `/secret-admin-path/` block, which stays. `location /static/` is unchanged and serves the admin's CSS and fonts through Django. Without the `/admin/` block, `/admin/` falls through to the single-page app and shows the site, not the admin. After copying the file: `sudo nginx -t` then `sudo systemctl reload nginx`. Check that `/admin/login/` shows the sign-in form and that `/static/admin/` assets answer 200.
5. Local dev: `frontend/vite.config.ts` proxies `/admin` and `/static` to `http://localhost:8000` next to `/api` and `/media`.

Break-glass if all staff are locked out: set `ADMIN_MFA_REQUIRED=false` in the env, restart `usam`, enrol, then set it back. Or reset one account: `python manage.py reset_staff_mfa --email <address> --reason "<why>"`.

## 5. Smoke checks

Replace the host. Each must pass before you call it done.

| Check | How | Expected |
|---|---|---|
| Health | `curl -s https://jobs.usamif.com/api/health/` (use the existing health path) | 200 |
| Site loads | open `/` in a browser, English and Arabic | no console errors, RTL fine |
| Login | log in as a normal candidate | success |
| Job list | open `/jobs`, open one job | list and detail load |
| Apply link | click Apply on a job | goes to the employer or ATS page, not an aggregator |
| Admin | log in as staff at `/admin/`; also open `/admin/console` | 2-step code prompt, then the admin home; `/admin/console` lands on `/admin/` |
| Old admin | open the existing admin dashboard | still works |
| Docs locked | `curl -s -o /dev/null -w "%{http_code}" https://jobs.usamif.com/api/docs/` while logged out | 401, 403 or redirect, not 200 |
| openapi | `curl -s -o /dev/null -w "%{http_code}" https://jobs.usamif.com/openapi.yaml` | 404 |
| AI key section | console, "AI Model & API Key" | opens, shows no key. Add the key and press Test. |
| Rashid | send one message | answers (with the gateway off it uses Bedrock) |
| Payments | checkout button | refused or hidden. Sandbox payment cannot be tested: no gateway credentials yet. |
| Celery | `journalctl -u celery-usam -n 20 --no-pager` | no errors |

## 5b. Search pages: sitemap, robots, job and company head (gap audit G2, G3)

The Django code (`apps/core/seo.py`, `apps/core/seo_head.py`) is live after the normal deploy, but nginx still serves the static `sitemap.xml` and `robots.txt` and the plain `index.html` until this snippet is installed. Setting: `FRONTEND_DIST_INDEX` (default `/var/www/usam/frontend/dist/index.html`, the built SPA index).

1. Copy the snippet: `sudo cp deploy/nginx/usam-seo.conf /etc/nginx/snippets/usam-seo.conf`
2. Back up the site file: `sudo cp /etc/nginx/sites-enabled/<site> /home/ubuntu/backups/<site>.pre-seo`
3. In the HTTPS `server` block, above `location / {`, add the line `include /etc/nginx/snippets/usam-seo.conf;`
4. `sudo nginx -t`. Reload only if it says "syntax is ok": `sudo systemctl reload nginx`. If it fails, put the backup file back and do not reload.
5. Check: `curl -s https://jobs.usamif.com/sitemap.xml` lists `/jobs/<slug>` and `/companies/<slug>` URLs. `curl -s https://jobs.usamif.com/jobs/<a real slug>` shows that job's title, `og:title` and, for an open job, `application/ld+json`. `curl -s -o /dev/null -w "%{http_code}" https://jobs.usamif.com/jobs/no-such-job` prints 404 and the body is still the SPA. Open `/jobs` and a job in a browser: the site loads as before.

## 6. Rollback

Use this if a smoke check fails and you cannot fix it fast.

1. Repoint the frontend symlink to the previous dated dist folder (written down in step 1).
2. Roll the code back:
   ```
   cd /var/www/usam
   git checkout $(cat /var/www/usam/PREV_SHA.txt)
   ```
   or `bash /var/www/usam/deploy/rollback.sh $(cat /var/www/usam/PREV_SHA.txt)` (check what it does first; it prompts to confirm).
3. Reinstall the old requirements: `pip install -r /var/www/usam/backend/requirements.txt`.
4. Database: the migrations only add tables, columns and rows, so old code runs on the new schema. Normally do NOT restore the dump. Restore only if data was damaged:
   `pg_restore --clean --if-exists -d "$DATABASE_URL" /var/backups/<dump file>` (this overwrites data written since the backup; stop and decide with the owner first).
5. `sudo nginx -t` then `sudo systemctl reload nginx`, then restart `usam`, `daphne`, `celery-usam`, `celery-beat-usam`.
6. Repeat the smoke checks for health, login, job list, apply link.

If `/admin` access is the only problem, use the MFA break-glass in section 4 instead of a full rollback.

## 7. After the deploy

- Super Admin: type the AI key, test it, and decide whether to turn the gateway on.
- Leave `checkout` OFF and `PAYMENTS_ENABLED` unset.
- Government tile stays hidden (`government_audience` OFF).
