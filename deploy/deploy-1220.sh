#!/bin/bash
# E-Career release 1220 = development merged into main. It adds to 1219: the new brand colours (the one change
# people can see), job trust signals / daily plan / company insight / Rashid upgrade moments (S14 B1-B5, all
# switches OFF), ads (FT-17, master switch `ads` OFF), the monthly self-development report (FT-18, switches OFF),
# Rashid living character parts 1 and 2 (spec 11: 17-state controller, Rive renderer behind a flag, lookAt/pointAt/
# highlight/guide, presentation modes, employer mode, reply emotion field, "what Rashid knows" panel — every new
# surface OFF by default, same as existing Rashid reactions/cosmetics), and FT-25 step 2 (Career's practice pages
# hidden behind `education_practice_visible`, OFF). All migrations are additive.
# Deploy only AFTER the 1220 release PR is merged into main WITH A MERGE COMMIT (not squash): part 1 checks that main
# contains the tip of the branch ecareer/release-1220-v2.
# Run on the server as ubuntu, one part at a time:
#   bash /tmp/deploy-1220.sh part1   # checks, backup, downloads the frontend build and checks its sha256; changes nothing live
#   bash /tmp/deploy-1220.sh part2   # deploy; undoes itself on any failure
#   bash /tmp/deploy-1220.sh part3   # live checks and before/after commit
#   bash /tmp/deploy-1220.sh undo    # back to the previous live commit
# No secret values are printed. No `exit`: every failure prints STOP and returns.
set -uo pipefail
APP=/var/www/usam
VENV=$APP/venv
SITE=/etc/nginx/sites-enabled/usam
STATE=/var/backups/usam-deploy-1220.state
H=https://jobs.usamif.com
REPO=mohamedsaber3108/E_Careerr
REL=ecareer/release-1220-v2
export DJANGO_SETTINGS_MODULE=config.settings.production
RESULTS=()
note(){ RESULTS+=("$1"); echo ">>> $1"; }
stop(){ echo "STOP: $1"; printf '%s\n' "${RESULTS[@]}"; return 1; }
live_sha(){ curl -s --max-time 20 "$H/health/" | grep -o '"git_sha": *"[0-9a-f]*"' | grep -o '[0-9a-f]\{7,\}'; }
mem_mb(){ awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; }
swap_mb(){ awk '/SwapFree/{print int($2/1024)}' /proc/meminfo; }

part1(){
  local FREE_MB STAMP PREV_DIST ENVF k LIVE0 MEM SWAP URL
  LIVE0=$(live_sha); note "live now (from /health/): ${LIVE0:-unreadable}"
  FREE_MB=$(df -Pm / | awk 'NR==2{print $4}')
  [ "$FREE_MB" -gt 4000 ] || { stop "only ${FREE_MB} MB free on /; need 4000 MB"; return 1; }
  MEM=$(mem_mb); SWAP=$(swap_mb)
  [ "$MEM" -gt 500 ] || { stop "only ${MEM} MB of memory available; need 500 MB. Stop other jobs first."; return 1; }
  note "disk: ${FREE_MB} MB free; memory: ${MEM} MB available, ${SWAP} MB swap free"
  STAMP=$(date +%Y%m%d-%H%M); BK=/var/backups/usam-$STAMP
  sudo mkdir -p "$BK" && sudo chown ubuntu: "$BK" && chmod 700 "$BK" || { stop "cannot create $BK"; return 1; }
  cd "$APP" || { stop "no $APP"; return 1; }
  PREV=$(git rev-parse HEAD); note "live commit on disk: ${PREV:0:7}"
  PREV_DIST=$(readlink -f "$APP/frontend/dist" 2>/dev/null || echo "")
  source "$VENV/bin/activate" || { stop "no venv $VENV"; return 1; }
  cd "$APP/backend" || { stop "no backend folder"; return 1; }
  python manage.py shell -c "import os,subprocess;from django.conf import settings as s;d=s.DATABASES['default'];e=dict(os.environ,PGPASSWORD=str(d['PASSWORD']));rc=subprocess.run(['pg_dump','-Fc','-h',d['HOST'] or 'localhost','-p',str(d['PORT'] or 5432),'-U',d['USER'],'-f','$BK/db.dump',d['NAME']],env=e).returncode;raise SystemExit(rc)" || { stop "database dump failed"; return 1; }
  [ -s "$BK/db.dump" ] || { stop "db.dump is empty"; return 1; }
  pg_restore -l "$BK/db.dump" > /dev/null || { stop "db.dump cannot be read back by pg_restore"; return 1; }
  note "backup db: $BK/db.dump ($(du -h "$BK/db.dump" | cut -f1)), read back ok"
  tar czf "$BK/code.tgz" -C "$APP" --exclude=node_modules --exclude=venv --exclude='frontend/dist-*' --exclude=.git --exclude=media . || { stop "code tarball failed"; return 1; }
  if [ -d "$APP/media" ]; then tar czf "$BK/media.tgz" -C "$APP" media || { stop "media tarball failed"; return 1; }; fi
  sudo cp "$SITE" "$BK/nginx-site.bak" || { stop "cannot back up $SITE"; return 1; }
  note "backup code, media, nginx: $BK"
  ENVF=$APP/backend/.env
  for k in SECRET_KEY ALLOWED_HOSTS DATABASE_URL FIELD_ENCRYPTION_KEY; do
    grep -q "^$k=." "$ENVF" || { stop "required $k missing in .env"; return 1; }
  done
  for k in PAYMENTS_ENABLED ALEXBANK_ALLOW_MOCK PAYMENTS_USE_MOCK AI_USE_MOCK EMAIL_USE_MOCK; do
    if grep -qiE "^$k=(1|true|yes|on)" "$ENVF"; then stop "$k is on in .env; turn it off first"; return 1; fi
  done
  note "env names: ok (values not printed)"
  git -C "$APP" fetch -q origin --tags || { stop "git fetch failed"; return 1; }
  git -C "$APP" fetch -q origin "$REL" || { stop "cannot fetch the release branch $REL"; return 1; }
  RELTIP=$(git -C "$APP" rev-parse FETCH_HEAD)
  git -C "$APP" merge-base --is-ancestor "$RELTIP" origin/main || { stop "release 1220 is not merged to main yet (main does not contain ${RELTIP:0:7}, the tip of $REL). Merge the release PR with a merge commit, not squash."; return 1; }
  note "release branch tip ${RELTIP:0:7} is in main"
  SHA=$(git -C "$APP" rev-parse origin/main)
  git -C "$APP" cat-file -e "$SHA^{commit}" || { stop "main commit not found"; return 1; }
  [ "$SHA" != "$PREV" ] || { stop "main is already the live commit (${SHA:0:7}); nothing to deploy"; return 1; }
  note "new commit (main): ${SHA:0:7}"
  # Frontend: use the build GitHub made for this exact commit when its sha256 matches; otherwise build on the server.
  DIST_MODE=build
  URL=https://github.com/$REPO/releases/download/frontend-dist-${SHA:0:12}
  if curl -fsSL --max-time 300 -o "$BK/frontend-dist-$SHA.tar.gz" "$URL/frontend-dist-$SHA.tar.gz" \
     && curl -fsSL --max-time 60 -o "$BK/frontend-dist-$SHA.tar.gz.sha256" "$URL/frontend-dist-$SHA.tar.gz.sha256"; then
    # No pipe into grep -q here: with pipefail, grep quits at the first match, tar gets SIGPIPE (exit 141) and the
    # good build was refused on the first live run. List to a file, then search the file.
    if (cd "$BK" && sha256sum -c "frontend-dist-$SHA.tar.gz.sha256") \
       && tar -tzf "$BK/frontend-dist-$SHA.tar.gz" > "$BK/dist-files.txt" && grep -qx './index.html' "$BK/dist-files.txt"; then
      DIST_MODE=asset; note "frontend: GitHub build downloaded, sha256 ok"
    else
      note "WARN frontend: downloaded build failed the sha256 or content check; it will not be used"
    fi
  else
    note "WARN frontend: GitHub build for ${SHA:0:12} not published yet (workflow 'Frontend dist' on main)"
  fi
  if [ "$DIST_MODE" = build ]; then
    if [ $((MEM + SWAP)) -lt 2800 ]; then
      stop "no verified GitHub build and only $((MEM + SWAP)) MB memory plus swap for a server build (need 2800). Wait for the 'Frontend dist' workflow to finish on main, then run part1 again."; return 1
    fi
    note "frontend: will be built on the server (fallback)"
  fi
  printf 'BK=%s\nPREV=%s\nPREV_DIST=%s\nSHA=%s\nLIVE0=%s\nDIST_MODE=%s\n' "$BK" "$PREV" "$PREV_DIST" "$SHA" "${LIVE0:-unreadable}" "$DIST_MODE" | sudo tee "$STATE" > /dev/null
  note "state saved: $STATE"
  return 0
}

load_state(){
  [ -f "$STATE" ] || { stop "no $STATE; run part1 first"; return 1; }
  BK=$(grep '^BK=' "$STATE" | cut -d= -f2-)
  PREV=$(grep '^PREV=' "$STATE" | cut -d= -f2-)
  PREV_DIST=$(grep '^PREV_DIST=' "$STATE" | cut -d= -f2-)
  SHA=$(grep '^SHA=' "$STATE" | cut -d= -f2-)
  LIVE0=$(grep '^LIVE0=' "$STATE" | cut -d= -f2-)
  DIST_MODE=$(grep '^DIST_MODE=' "$STATE" | cut -d= -f2-)
  [ -n "$BK" ] && [ -n "$PREV" ] && [ -n "$SHA" ] || { stop "state file is incomplete"; return 1; }
  return 0
}

undo(){
  load_state || return 1
  echo "!!! UNDO to ${PREV:0:7}"
  cd "$APP" && git checkout -q --detach "$PREV"
  if [ -n "$PREV_DIST" ]; then ln -sfn "$PREV_DIST" "$APP/frontend/dist"; fi
  sudo cp "$BK/nginx-site.bak" "$SITE"
  if sudo nginx -t; then sudo systemctl reload nginx; else echo "STOP: nginx test failed after undo; send this output to the Lead"; fi
  source "$VENV/bin/activate" && pip install -q -r "$APP/backend/requirements.txt" > /dev/null 2>&1
  sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
  echo "Code, packages, frontend and services are back on ${PREV:0:7}."
  echo "New database tables stay (additive; old code ignores them)."
  echo "Restore the database ONLY if data is damaged (overwrites everything since the backup):"
  echo "  pg_restore --clean --if-exists -d <database> $BK/db.dump"
  return 0
}

fail2(){ stop "$1"; undo; return 1; }

part2(){
  load_state || return 1
  local ENVF=$APP/backend/.env STAMP s NOW
  STAMP=$(date +%Y%m%d-%H%M)
  addenv(){ grep -q "^$1=" "$ENVF" || { echo "$1=$2" >> "$ENVF"; note "env added: $1 (default)"; }; }
  addenv AI_DEGRADE_MAX_TOKENS 256
  addenv AI_COST_EGP_PER_USD 0
  cd "$APP" || { fail2 "no $APP"; return 1; }
  git checkout -q --detach "$SHA" || { fail2 "cannot check out $SHA"; return 1; }
  [ "$(git rev-parse HEAD)" = "$SHA" ] || { fail2 "HEAD is not $SHA"; return 1; }
  note "code: ${SHA:0:7} (was ${PREV:0:7})"
  if [ -e "$APP/frontend/dist" ] && [ ! -L "$APP/frontend/dist" ]; then
    mv "$APP/frontend/dist" "$APP/frontend/dist-prev-$STAMP" && ln -s "$APP/frontend/dist-prev-$STAMP" "$APP/frontend/dist" || { fail2 "cannot turn dist into a symlink"; return 1; }
    sed -i "s|^PREV_DIST=.*|PREV_DIST=$APP/frontend/dist-prev-$STAMP|" "$STATE" 2>/dev/null || sudo sed -i "s|^PREV_DIST=.*|PREV_DIST=$APP/frontend/dist-prev-$STAMP|" "$STATE"
    PREV_DIST="$APP/frontend/dist-prev-$STAMP"
  fi
  source "$VENV/bin/activate"
  pip install -q -r "$APP/backend/requirements.txt" > "$BK/pip.txt" 2>&1 || { tail -20 "$BK/pip.txt"; fail2 "pip install failed"; return 1; }
  note "pip: ok"
  cd "$APP/backend"
  python manage.py migrate --plan -v 2 > "$BK/migrate-plan.txt" 2>&1 || { fail2 "migrate plan failed"; return 1; }
  if grep -qiE "Delete model|Remove field|Remove constraint|Remove index|Rename" "$BK/migrate-plan.txt"; then
    grep -iE "Delete model|Remove field|Remove constraint|Remove index|Rename" "$BK/migrate-plan.txt"
    fail2 "migrate plan has a delete or rename"; return 1
  fi
  note "migrate plan: $(grep -cE '^ *[a-z_]+\.[0-9]{4}' "$BK/migrate-plan.txt") migrations, none destructive"
  python manage.py migrate --noinput || { fail2 "migrate failed"; return 1; }
  python manage.py makemigrations --check --dry-run > /dev/null || { fail2 "models and migrations differ"; return 1; }
  python manage.py collectstatic --noinput > /dev/null || { fail2 "collectstatic failed"; return 1; }
  python manage.py check --deploy --fail-level ERROR > "$BK/check-deploy.txt" 2>&1 || { tail -20 "$BK/check-deploy.txt"; fail2 "check --deploy failed"; return 1; }
  note "migrate, collectstatic, check --deploy: ok"
  cd "$APP/frontend"
  if [ "$DIST_MODE" = asset ]; then
    (cd "$BK" && sha256sum -c "frontend-dist-$SHA.tar.gz.sha256" > /dev/null) || { fail2 "frontend build sha256 no longer matches"; return 1; }
    mkdir -p "dist-$STAMP" && tar -xzf "$BK/frontend-dist-$SHA.tar.gz" -C "dist-$STAMP" || { fail2 "cannot unpack the frontend build"; return 1; }
    note "frontend: unpacked the GitHub build (sha256 checked)"
  else
    npm ci --no-audit --no-fund > "$BK/npm-ci.txt" 2>&1 || { fail2 "npm ci failed"; return 1; }
    NODE_OPTIONS=--max-old-space-size=3072 npx vite build --outDir "dist-$STAMP" > "$BK/build.txt" 2>&1 || { tail -20 "$BK/build.txt"; fail2 "frontend build failed"; return 1; }
    note "frontend: built on the server"
  fi
  [ -f "dist-$STAMP/index.html" ] || { fail2 "no index.html in the new build"; return 1; }
  ln -sfn "$APP/frontend/dist-$STAMP" "$APP/frontend/dist"
  note "frontend: dist -> dist-$STAMP"
  sudo nginx -t || { fail2 "nginx test failed"; return 1; }
  sudo systemctl reload nginx
  cd "$APP/backend"
  python manage.py shell -c "from apps.core.models import FeatureFlag as F;from apps.core.audit import record;n=F.objects.filter(key__in=['voice','voice_realtime']).update(is_enabled=False);record(action='flags.voice_off',target='deploy',reason='owner order: voice OFF until the owner tests it');print('voice flags off',n)" || { fail2 "could not turn voice off"; return 1; }
  note "voice: OFF (audited)"
  sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
  sleep 12
  for s in usam daphne-usam celery-usam celery-beat-usam nginx; do
    systemctl is-active --quiet $s || { journalctl -u $s -n 30 --no-pager; fail2 "service $s is not running"; return 1; }
  done
  note "services active: usam daphne-usam celery-usam celery-beat-usam nginx"
  for s in 1 2 3 4 5 6; do
    NOW=$(live_sha)
    [ "${NOW:0:7}" = "${SHA:0:7}" ] && break
    sleep 5
  done
  if [ "${NOW:0:7}" = "${SHA:0:7}" ]; then note "health git_sha is now ${NOW:0:7}"; else fail2 "health shows ${NOW:-nothing}, want ${SHA:0:7}"; return 1; fi
  python manage.py reindex_jobs_visibility --apply > "$BK/reindex.txt" 2>&1 && note "search index: rebuilt" || note "WARN search index: see $BK/reindex.txt"
  return 0
}

part3(){
  load_state || return 1
  local FAILS=0 LIVE
  chk(){ local name=$1 want=$2 url=$3; shift 3
    local code; code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 20 "$@" "$url")
    if [[ " $want " == *" $code "* ]]; then note "PASS $name $code"; else note "FAIL $name $code (want $want)"; FAILS=$((FAILS+1)); fi; }
  chk health        "200"         $H/health/
  chk ready         "200"         $H/health/ready/
  chk job-list-api  "200"         "$H/api/v1/jobs/?page_size=20"
  chk plans         "200"         $H/api/v1/core/plans/
  chk spa-index     "200"         $H/
  chk jobs-page     "200"         $H/jobs
  chk pricing-page  "200"         $H/pricing
  chk admin-me-anon "401 403"     $H/api/v1/admin-api/me/
  chk old-cv-folder "404"         $H/media/cvs/test.pdf
  chk mpgs-webhook  "401 403"     $H/api/v1/payments/webhooks/mpgs/ -X POST -H "Content-Type: application/json" -d "{}"
  chk admin-login   "200"         $H/admin/login/
  chk admin-anon    "302"         $H/admin/
  chk admin-lang-ar "200"         $H/admin/login/ -H "Accept-Language: ar"
  chk sitemap       "200"         $H/sitemap.xml
  chk robots        "200"         $H/robots.txt
  chk help-page     "200"         $H/help
  chk tracker-anon  "401 403"     $H/api/v1/jobs/tracker/
  chk ws-rashid     "403"         $H/ws/rashid/ --http1.1 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" -H "Origin: $H"
  LIVE=$(live_sha)
  note "live commit BEFORE this deploy: ${LIVE0:-unreadable}"
  note "live commit AFTER this deploy:  ${LIVE:-unreadable}"
  if [ "${SHA:0:7}" = "${LIVE:0:7}" ]; then note "PASS health git_sha ${LIVE:0:7}"; else note "FAIL health git_sha ${LIVE:-none} (want ${SHA:0:7})"; FAILS=$((FAILS+1)); fi
  cd "$APP/backend" && source "$VENV/bin/activate"
  python manage.py shell -c "from apps.core.models import FeatureFlag as F;print('flags',{f.key:f.is_enabled for f in F.objects.filter(key__in=['native_quick_apply','entitlements_enforced','entitlements_shadow','ai_prompt_cache','ai_batch_jobs','ai_semantic_cache','ai_auto_route','rashid_reactions','rashid_cosmetics','weekly_career_digest','voice','voice_realtime','ads','job_trust_signals','daily_plan','company_insight','rashid_upgrade_moments','monthly_report','monthly_report_email','education_practice_visible'])})" | tee "$BK/flags.txt"
  # The cost levers and every feature new this release must start OFF. A missing row also counts as OFF.
  if python manage.py shell -c "from apps.core.models import FeatureFlag as F;raise SystemExit(F.objects.filter(key__in=['ai_batch_jobs','ai_semantic_cache','ai_auto_route','rashid_reactions','ads','job_trust_signals','daily_plan','company_insight','rashid_upgrade_moments','monthly_report','monthly_report_email'],is_enabled=True).count())"; then
    note "PASS cost levers and this release's new features are OFF"
  else
    note "FAIL a switch is ON after deploy (check \$BK/flags.txt: ai_batch_jobs, ai_semantic_cache, ai_auto_route, rashid_reactions, ads, job_trust_signals, daily_plan, company_insight, rashid_upgrade_moments, monthly_report or monthly_report_email)"; FAILS=$((FAILS+1))
  fi
  if [ "$FAILS" -ne 0 ]; then
    stop "$FAILS live checks failed. To go back to ${PREV:0:7} run: bash /tmp/deploy-1220.sh undo"; return 1
  fi
  echo
  echo "================ DEPLOYED ================"
  echo "commit : $(git -C "$APP" rev-parse HEAD)"
  echo "backup : $BK"
  echo "before : ${LIVE0:-unreadable}   after: ${LIVE:0:12}"
  printf '%s\n' "${RESULTS[@]}"
  echo "Undo: bash /tmp/deploy-1220.sh undo"
  grep -q "^SES_SNS_TOPIC_ARN=." "$APP/backend/.env" && echo "SES_SNS_TOPIC_ARN: set" || echo "TODO owner: set SES_SNS_TOPIC_ARN in .env (SES bounces are refused until then), then restart usam."
  return 0
}

case "${1:-}" in
  part1) if part1; then echo "PART 1 OK. Next: bash /tmp/deploy-1220.sh part2"; else echo "STOP in part 1. Nothing live was changed."; fi ;;
  part2) if part2; then echo "PART 2 OK. Next: bash /tmp/deploy-1220.sh part3"; else echo "STOP in part 2. The site was put back on the previous commit. Send the output to the Lead."; fi ;;
  part3) if part3; then echo "PART 3 OK. Deploy is done."; else echo "STOP in part 3. Send the output to the Lead."; fi ;;
  undo)  if undo; then echo "UNDO done."; else echo "STOP: undo could not read its state file."; fi ;;
  *) echo "STOP: say which part: part1, part2, part3 or undo" ;;
esac
