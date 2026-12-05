# ecareer VERIFY_COMMANDS (2026-12-05)

Run these yourself. Each has the answer you should get. No secret is printed. Env var names only.
Branch note: the server deploys from `development`, not `main`.

## 1. On a laptop

```bash
git clone https://github.com/mohamedsaber3108/E_Careerr.git && cd E_Careerr
git fetch --all --prune
git rev-parse --short origin/development
git rev-parse --short origin/main
git branch -r --no-merged origin/development
git rev-list --count origin/main..origin/development
git rev-list --count origin/development..origin/main
```

You should see (as of 2026-12-05, may be newer):
- development: 4b85831 or newer.
- main: 1a7fb51 or newer (the closeout docs merge; the last code commit is 03c8d2d).
- 22 branches not merged into development, plus origin/main. They include closeout/2026-12-05, ecareer/feat-admin-audit-screen, feat-admin-role-assignment-api, feat-admin-roles-screen, fix-sources-rbac-public-fields, feat-scraper-politeness, feat-source-health-table, feat-health-git-sha, fix-detail-source-url-visitors, develop, local/*, archive/*.
- 708 and 45.

## 2. On the server (usam-backend, /var/www/usam, service usam.service)

Read only.

```bash
O=$(stat -c %U /var/www/usam); sudo -u $O git -C /var/www/usam rev-parse --short HEAD
sudo -u $O git -C /var/www/usam status --short --untracked-files=no | wc -l
readlink -f /var/www/usam/frontend/dist
systemctl is-active usam.service
```

You should see: 4b85831 (live since 2026-12-05; before it was f416098), then 0, then /var/www/usam/frontend/dist-2026-12-05-1500, then active.

Compare with the repo (on the laptop, after step 1):

```bash
git merge-base --is-ancestor 4b85831 origin/development && echo "live is inside development"
git log --oneline 4b85831..origin/development
```

You should see: "live is inside development", then no commits (live is the development tip, unless newer merges came after). Live is not in main: `git merge-base --is-ancestor 4b85831 origin/main` gives no output and exit 1.

## 3. Public checks

```bash
S=https://jobs.usamif.com
curl -s -o /dev/null -w "health %{http_code}\n" $S/health/
curl -s $S/health/
curl -s -o /dev/null -w "home %{http_code}\n" $S/
curl -s -o /dev/null -w "jobs %{http_code}\n" $S/app/jobs
curl -s -o /dev/null -w "company %{http_code}\n" $S/app/companies/databricks
curl -s -o /dev/null -w "stats no login %{http_code}\n" $S/api/v1/analytics/stats/
curl -s "$S/api/v1/jobs/?company=databricks&page_size=1"
```

You should see: health 200 with {"status":"healthy","database":"ok"}, home 200, jobs 200, company 200, stats no login 401 or 403, and a JSON body whose data.count is a number. Checked by chat-3 on 2026-12-05: 200, 200, 200, 200 and 401. Databricks showed 601 jobs (about 894 on 2026-12-04; jobs expired, the number changes with live data). The served index loads assets/index-Ir7Cds5C.js.

By eye, hard refresh (Ctrl+Shift+R):
1. /app/companies/databricks shows job cards and "Showing 100 of 894 jobs".
2. A job with a verified link shows Direct Apply, and Apply Now goes to the employer site.
3. A job without a verified link shows "Apply link not verified yet".
4. Admin overview shows the Verified Apply URL card.
5. After PR 67 only: an employer-posted job shows "Apply here on E-Career", and a past-deadline job shows Expired.

## 4. Build and test

Backend tests (as CI does: SQLite test settings, from the `backend` folder). Set a throwaway encryption key and turn off cloud metadata lookups:

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements/base.txt -r requirements.txt pytest==8.2.2 pytest-django==4.8.0 pytest-cov==5.0.0 factory-boy==3.3.0
export FIELD_ENCRYPTION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" AWS_EC2_METADATA_DISABLED=true DJANGO_SETTINGS_MODULE=config.settings.test
mkdir -p logs && pytest -q --ds=config.settings.test
```

You should see: all pass except the known deselected scrapling tests (CI deselects 4 in apps/scraper/extraction_runners/tests_scrapling_runner.py). Full-install note: CI strips the heavy ML packages (docling, easyocr, pdf2image, bertopic, sentence-transformers, torch). After the run, `git restore audit/LEGAL_LINK_VERIFICATION.md` (a test rewrites it).

Frontend (from the `frontend` folder):

```bash
cd frontend
npm ci
npx tsc --noEmit -p tsconfig.app.json
npm test
npm run build
```

You should see: no type errors, tests pass, build ends with built in ... seconds. CI uses Node 22 and Python 3.11 (`.github/workflows/ci.yml` on development).

## 5. Redeploy

No sheet covers main. Main is not a deploy source.

Already done on 2026-12-05: the owner took live from f416098 to 4b85831 (the development tip) with the sheet below, and the checks passed (see CHECKLIST, "Update 2026-12-05 ecareer live"). Use the blocks below only for a later deploy; the expected old sha then is 4b85831, not f416098. Not done yet: the owner browser check for PR 67 (part 3 Step 6b).

Sheet used: `outputs/ecareer/DEPLOY_NOW_e671193_part1.md`, `_part2.md`, `_part3.md` in usam-ops-status (branch status-latest). It took live f416098 to e671193 (PR 67). The development tip 4b85831 adds only one test file, so the running site is the same. It has no migration, no new package and no new env name. PAYMENTS_ENABLED stays off. It does not cover PRs 60 to 66 and 68 (not merged). If PR 66 merges, its env names SCRAPER_USER_AGENT, SCRAPER_MIN_INTERVAL_SECONDS and GIT_SHA need a new sheet.

Order. One part at a time. Stop if the output does not match.

Part 1, Step 1 (checks, read only). The expected result: owner is a user name, short sha f416098, 0, a diff line "10 files changed", 0, free disk 2 GB or more, active.

```bash
X=e6711934cf98a5b2de4805da3caff63305e2f2a6; O=$(stat -c %U /var/www/usam); cd /var/www/usam && echo "owner=$O" && sudo -u $O git rev-parse --short HEAD && sudo -u $O git status --short --untracked-files=no | wc -l && sudo -u $O git fetch origin && sudo -u $O git diff --stat HEAD $X | tail -1 && sudo -u $O git diff --name-only HEAD $X | grep -c -E "migrations/|requirements|package.json|package-lock.json" ; df -h / | tail -1 && free -m && uptime && systemctl is-active usam.service
```

Part 1, Step 2 (backup first: database dump plus the rollback sha and dist). Expected: db.dump larger than 0, rollback-sha.txt, rollback-dist.txt, folder about 0.1 to 0.3 GB.

```bash
O=$(stat -c %U /var/www/usam); D=$(date +%F-%H%M); B=$HOME/ecareer-backup-$D; mkdir -p $B && chmod 700 $B && echo $B > ~/ecareer-backup-dir.txt && cd /var/www/usam/backend && U=$(sudo -u $O grep -E "^DATABASE_URL=" .env | cut -d= -f2- | tr -d "'\"") && test -n "$U" && sudo -u $O pg_dump -Fc "$U" > $B/db.dump && sudo -u $O git -C /var/www/usam rev-parse HEAD > $B/rollback-sha.txt && readlink -f /var/www/usam/frontend/dist > $B/rollback-dist.txt && ls -l $B && du -sh $B
```

Part 2, Step 3 (code, no migration). Expected: the full e671193 sha, "No planned migration operations", no Error line.

```bash
X=e6711934cf98a5b2de4805da3caff63305e2f2a6; O=$(stat -c %U /var/www/usam); P=/var/www/usam/venv/bin; cd /var/www/usam && sudo -u $O git checkout --detach $X && sudo -u $O git rev-parse HEAD && cd backend && sudo -u $O $P/python manage.py migrate --plan | tail -3 && sudo -u $O $P/python manage.py check --deploy 2>&1 | tail -3
```

Part 2, Step 4 (build the frontend, memory capped). Expected: "BUILT dist-<date>". Write that folder name down.

```bash
O=$(stat -c %U /var/www/usam); D=$(date +%F-%H%M); cd /var/www/usam/frontend && sudo -u $O env NODE_OPTIONS=--max-old-space-size=1024 nice -n 10 npm ci && sudo -u $O env NODE_OPTIONS=--max-old-space-size=1024 nice -n 10 npx vite build --outDir /var/www/usam/frontend/dist-$D && test -s dist-$D/index.html && echo "BUILT dist-$D"
```

Part 2, Step 5 (switch and restart). Put the Step 4 folder in N=. Expected: nginx test is successful, active, RESULT 200.

```bash
N=dist-YYYY-MM-DD-HHMM; O=$(stat -c %U /var/www/usam); cd /var/www/usam/frontend && test -s $N/index.html && test -L dist && C=$(readlink -f dist) && { if [ -d dist.prev ] && [ ! -L dist.prev ]; then sudo -u $O mv dist.prev dist.old-$(date +%F-%H%M); fi; } && sudo -u $O ln -sfn "$C" dist.prev && sudo -u $O ln -sfn /var/www/usam/frontend/$N dist && sudo nginx -t && sudo systemctl reload nginx && systemctl list-units 'usam*' --type=service --no-legend --plain | awk '{print $1}' | xargs sudo systemctl restart && sleep 20 && systemctl is-active usam.service && curl -s -o /dev/null -w "RESULT %{http_code}\n" https://jobs.usamif.com/health/
```

Part 3, Step 6a (logs). Expected: 0, nothing, 0.

```bash
sudo journalctl -u usam.service --since "10 min ago" --no-pager | grep -c -E "Traceback|ERROR|CRITICAL" ; sudo journalctl -u usam.service --since "10 min ago" --no-pager | grep -E "Traceback|ERROR|CRITICAL" | tail -5 ; sudo tail -n 20 /var/log/nginx/error.log | grep -c -E "\[(error|crit|emerg)\]"
```

Part 3, Step 6b: the public checks from step 3 above, plus the by-eye list.

Undo (Part 3, Step 7). No migration ran, so the database stays. Expected: "back to <sha> and <dist>", nginx test successful, the old short sha (f416098), RESULT 200.

```bash
O=$(stat -c %U /var/www/usam); B=$(cat ~/ecareer-backup-dir.txt); R=$(cat $B/rollback-sha.txt); P=$(cat $B/rollback-dist.txt); echo "back to $R and $P"; cd /var/www/usam && sudo -u $O git checkout --detach "$R" && test -s "$P/index.html" && sudo -u $O ln -sfn "$P" frontend/dist && sudo nginx -t && sudo systemctl reload nginx && systemctl list-units 'usam*' --type=service --no-legend --plain | awk '{print $1}' | xargs sudo systemctl restart && sleep 20 && sudo -u $O git rev-parse --short HEAD && curl -s -o /dev/null -w "RESULT %{http_code}\n" https://jobs.usamif.com/health/
```

Last resort (ask first): restore the database from the db.dump in the backup folder. It replaces the whole database.

Risk: the backup folder holds a database copy. Keep it private and remove it when the deploy is accepted.
