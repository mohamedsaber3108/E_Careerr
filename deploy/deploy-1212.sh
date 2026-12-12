#!/bin/bash
# E-Career deploy 1212 (release PR 194, main 0336805). Replaces 1211, which was never run.
# Brings live from 2d68fe1 to this commit in one step:
#   1211 part: first-visit dialog keeps Skip in view (FE-02), whole-word place filter (FT-26),
#              no fake employer applicant from platform-job apply paths (FT-05 follow-up),
#              other people's names hidden in no-PII mode (AI-11 follow-up).
#   1212 part: salary insights sample size, date, currency, range, Egypt first (FT-14),
#              Similar jobs carousel (FE-11), state animations (FE-09), real onboarding tour (FE-10).
# No migrations, no package changes. Voice stays OFF. Payments OFF.
# Run on the server as ubuntu, one part at a time:
#   bash /tmp/deploy-1212.sh part1     (backup and checks, changes nothing live)
#   bash /tmp/deploy-1212.sh part2     (deploy; undoes itself if a step fails)
#   bash /tmp/deploy-1212.sh part3     (live checks)
#   bash /tmp/deploy-1212.sh undo      (back to the previous live commit)
# Prints no secret values. Never uses exit: every failure prints a STOP line and returns.
set -uo pipefail
SHA=033680535da160af774b909b9a0d4f1834a99020
APP=/var/www/usam
VENV=$APP/venv
SITE=/etc/nginx/sites-enabled/usam
SNIP=/etc/nginx/snippets/usam-batch5.conf
SEO=/etc/nginx/snippets/usam-seo.conf
STATE=/var/backups/usam-deploy-1212.state
H=https://jobs.usamif.com
export DJANGO_SETTINGS_MODULE=config.settings.production
RESULTS=()
note(){ RESULTS+=("$1"); echo ">>> $1"; }
stop(){ echo "STOP: $1"; printf '%s\n' "${RESULTS[@]}"; return 1; }

part1(){
  if ! [[ "$SHA" =~ ^[0-9a-f]{40}$ ]]; then stop "SHA in this file is not a full commit id; ask the Lead for the right file"; return 1; fi
  local FREE_MB; FREE_MB=$(df -Pm / | awk 'NR==2{print $4}')
  [ "$FREE_MB" -gt 4000 ] || { stop "only ${FREE_MB} MB free on /; need 4000 MB"; return 1; }
  note "disk: ${FREE_MB} MB free"
  local STAMP BK PREV PREV_DIST
  STAMP=$(date +%Y%m%d-%H%M); BK=/var/backups/usam-$STAMP
  sudo mkdir -p "$BK" && sudo chown ubuntu: "$BK" && chmod 700 "$BK" || { stop "cannot create $BK"; return 1; }
  cd "$APP" || { stop "no $APP"; return 1; }
  PREV=$(git rev-parse HEAD)
  note "live commit now: ${PREV:0:7}"
  PREV_DIST=$(readlink -f "$APP/frontend/dist" 2>/dev/null || echo "")
  source "$VENV/bin/activate" || { stop "no venv $VENV"; return 1; }
  cd "$APP/backend" || { stop "no backend folder"; return 1; }
  python manage.py shell -c "import os,subprocess;from django.conf import settings as s;d=s.DATABASES['default'];e=dict(os.environ,PGPASSWORD=str(d['PASSWORD']));rc=subprocess.run(['pg_dump','-Fc','-h',d['HOST'] or 'localhost','-p',str(d['PORT'] or 5432),'-U',d['USER'],'-f','$BK/db.dump',d['NAME']],env=e).returncode;raise SystemExit(rc)" || { stop "database dump failed"; return 1; }
  [ -s "$BK/db.dump" ] || { stop "db.dump is empty"; return 1; }
  note "backup db: $BK/db.dump ($(du -h "$BK/db.dump" | cut -f1))"
  tar czf "$BK/code.tgz" -C "$APP" --exclude=node_modules --exclude=venv --exclude='frontend/dist-*' --exclude=.git --exclude=media . || { stop "code tarball failed"; return 1; }
  if [ -d "$APP/media" ]; then tar czf "$BK/media.tgz" -C "$APP" media || { stop "media tarball failed"; return 1; }; fi
  sudo cp "$SITE" "$BK/nginx-site.bak" || { stop "cannot back up $SITE"; return 1; }
  if [ -f "$SEO" ]; then sudo cp "$SEO" "$BK/usam-seo.conf.bak"; fi
  note "backup code, .env, media, nginx: $BK"
  local ENVF=$APP/backend/.env k
  for k in SECRET_KEY ALLOWED_HOSTS DATABASE_URL FIELD_ENCRYPTION_KEY; do
    grep -q "^$k=." "$ENVF" || { stop "required $k missing in .env"; return 1; }
  done
  for k in PAYMENTS_ENABLED ALEXBANK_ALLOW_MOCK PAYMENTS_USE_MOCK AI_USE_MOCK EMAIL_USE_MOCK; do
    if grep -qiE "^$k=(1|true|yes|on)" "$ENVF"; then stop "$k is on in .env; turn it off first"; return 1; fi
  done
  note "env names: ok (values not printed)"
  git -C "$APP" fetch -q origin --tags || { stop "git fetch failed"; return 1; }
  git -C "$APP" cat-file -e "$SHA^{commit}" || { stop "commit $SHA not found after fetch"; return 1; }
  note "new commit found: ${SHA:0:7}"
  printf 'BK=%s\nPREV=%s\nPREV_DIST=%s\n' "$BK" "$PREV" "$PREV_DIST" | sudo tee "$STATE" > /dev/null
  note "state saved: $STATE"
  return 0
}

load_state(){
  [ -f "$STATE" ] || { stop "no $STATE; run part1 first"; return 1; }
  BK=$(grep '^BK=' "$STATE" | cut -d= -f2-)
  PREV=$(grep '^PREV=' "$STATE" | cut -d= -f2-)
  PREV_DIST=$(grep '^PREV_DIST=' "$STATE" | cut -d= -f2-)
  [ -n "$BK" ] && [ -n "$PREV" ] || { stop "state file is incomplete"; return 1; }
  return 0
}

undo(){
  load_state || return 1
  echo "!!! UNDO to ${PREV:0:7}"
  cd "$APP" && git checkout -q --detach "$PREV"
  if [ -n "$PREV_DIST" ]; then ln -sfn "$PREV_DIST" "$APP/frontend/dist"; fi
  sudo cp "$BK/nginx-site.bak" "$SITE"
  if [ -f "$BK/usam-seo.conf.bak" ]; then sudo cp "$BK/usam-seo.conf.bak" "$SEO"; fi
  if sudo nginx -t; then sudo systemctl reload nginx; else echo "STOP: nginx test failed after undo; send this output to the Lead"; fi
  source "$VENV/bin/activate" && pip install -q -r "$APP/backend/requirements.txt" > /dev/null 2>&1
  sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
  echo "Code, packages, frontend and nginx are back on ${PREV:0:7}."
  echo "New database tables stay (additive; old code ignores them). Voice stays OFF."
  echo "Restore the database ONLY if data is damaged (overwrites everything since the backup):"
  echo "  pg_restore --clean --if-exists -d <database> $BK/db.dump"
  return 0
}

fail2(){ stop "$1"; undo; return 1; }

part2(){
  load_state || return 1
  local ENVF=$APP/backend/.env STAMP
  STAMP=$(date +%Y%m%d-%H%M)
  addenv(){ grep -q "^$1=" "$ENVF" || { echo "$1=$2" >> "$ENVF"; note "env added: $1 (default)"; }; }
  addenv NUM_PROXIES 1
  addenv PRIVATE_MEDIA_ROOT $APP/backend/private_media
  addenv EMAIL_CENTER_APPROVAL_THRESHOLD 100
  addenv EMAIL_CENTER_CHECK_MX true
  addenv EMAIL_CENTER_ENV_DAILY_CAP 200
  addenv FRONTEND_DIST_INDEX $APP/frontend/dist/index.html
  cd "$APP" || { fail2 "no $APP"; return 1; }
  git checkout -q --detach "$SHA" || { fail2 "cannot check out $SHA"; return 1; }
  [ "$(git rev-parse HEAD)" = "$SHA" ] || { fail2 "HEAD is not $SHA"; return 1; }
  note "code: ${SHA:0:7} (was ${PREV:0:7})"
  if [ -e "$APP/frontend/dist" ] && [ ! -L "$APP/frontend/dist" ]; then
    mv "$APP/frontend/dist" "$APP/frontend/dist-prev-$STAMP" && ln -s "$APP/frontend/dist-prev-$STAMP" "$APP/frontend/dist" || { fail2 "cannot turn dist into a symlink"; return 1; }
  fi
  source "$VENV/bin/activate"
  pip install -q -r "$APP/backend/requirements.txt" > "$BK/pip.txt" 2>&1 || { tail -20 "$BK/pip.txt"; fail2 "pip install failed"; return 1; }
  note "pip: ok"
  sudo install -d -o ubuntu -g ubuntu -m 700 "$APP/backend/private_media" || { fail2 "private_media folder"; return 1; }
  cd "$APP/backend"
  python manage.py preflight_env || { fail2 "preflight_env failed"; return 1; }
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
  npm ci --no-audit --no-fund > "$BK/npm-ci.txt" 2>&1 || { fail2 "npm ci failed"; return 1; }
  NODE_OPTIONS=--max-old-space-size=3072 npx vite build --outDir "dist-$STAMP" > "$BK/build.txt" 2>&1 || { fail2 "frontend build failed"; return 1; }
  [ -f "dist-$STAMP/index.html" ] || { fail2 "no index.html in the new build"; return 1; }
  ln -sfn "$APP/frontend/dist-$STAMP" "$APP/frontend/dist"
  note "frontend: dist -> dist-$STAMP"
  # nginx: search pages snippet. One include line in the HTTPS server block, right under the batch 5
  # include line (added by the 1208 deploy, so it is known to sit in the HTTPS block).
  sudo cp "$APP/deploy/nginx/usam-seo.conf" "$SEO" || { fail2 "cannot copy usam-seo.conf"; return 1; }
  if ! sudo grep -q "usam-seo.conf" "$SITE"; then
    sudo grep -q "include $SNIP;" "$SITE" || { fail2 "batch 5 include line not found in $SITE; send this to the Lead"; return 1; }
    sudo sed -i "s|^\( *\)include $SNIP;|&\n\1include $SEO;|" "$SITE" || { fail2 "cannot add the seo include line"; return 1; }
  fi
  [ "$(sudo grep -c "include $SEO;" "$SITE")" = "1" ] || { fail2 "seo include line must appear exactly once"; return 1; }
  sudo grep -q "usam-seo.conf" "$SITE" || { fail2 "seo include line not in $SITE"; return 1; }
  if sudo nginx -t; then sudo systemctl reload nginx; else fail2 "nginx -t failed with usam-seo.conf"; return 1; fi
  note "nginx: usam-seo.conf active"
  # voice OFF (owner order), audited; then restart so every worker reads it
  cd "$APP/backend"
  python manage.py shell -c "from apps.core.models import FeatureFlag as F;from apps.core.audit import record;n=F.objects.filter(key__in=['voice','voice_realtime']).update(is_enabled=False);record(action='flags.voice_off',target='deploy',reason='owner order: voice OFF until the owner tests it');print('voice flags off',n)" || { fail2 "could not turn voice off"; return 1; }
  note "voice: OFF (audited)"
  sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
  sleep 12
  local s
  for s in usam daphne-usam celery-usam celery-beat-usam nginx; do
    systemctl is-active --quiet $s || { journalctl -u $s -n 30 --no-pager; fail2 "service $s is not running"; return 1; }
  done
  note "services active: usam daphne-usam celery-usam celery-beat-usam nginx"
  python manage.py reindex_jobs_visibility --apply > "$BK/reindex.txt" 2>&1 && note "search index: rebuilt" || note "WARN search index: see $BK/reindex.txt"
  return 0
}

part3(){
  load_state || return 1
  local FAILS=0
  chk(){ local name=$1 want=$2 url=$3; shift 3
    local code; code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 20 "$@" "$url")
    if [[ " $want " == *" $code "* ]]; then note "PASS $name $code"; else note "FAIL $name $code (want $want)"; FAILS=$((FAILS+1)); fi; }
  chk health        "200"         $H/health/
  chk ready         "200"         $H/health/ready/
  chk job-list-api  "200"         "$H/api/v1/jobs/?page_size=1"
  chk plans         "200"         $H/api/v1/core/plans/
  chk spa-index     "200"         $H/
  chk jobs-page     "200"         $H/jobs
  chk pricing-page  "200"         $H/pricing
  chk admin-me-anon "401 403"     $H/api/v1/admin-api/me/
  chk openapi-yaml  "404"         $H/openapi.yaml
  chk old-cv-folder "404"         $H/media/cvs/test.pdf
  chk mpgs-webhook  "401 403"     $H/api/v1/payments/webhooks/mpgs/ -X POST -H "Content-Type: application/json" -d "{}"
  chk favicon-svg   "200"         "$H/favicon.svg?v=2"
  chk manifest      "200"         "$H/manifest.json?v=2"
  chk email-logo    "200"         "$H/brand/usam-jobs-email-logo.png?v=2"
  chk admin-login   "200"         $H/admin/login/
  chk admin-anon    "302"         $H/admin/
  chk admin-lang-ar "200"         $H/admin/login/ -H "Accept-Language: ar"
  chk email-center  "302"         $H/admin/email-center/settings/
  chk ses-webhook   "400 403"     $H/emails/ses-webhook/ -X POST -H "Content-Type: application/json" -d "{}"
  chk sitemap       "200"         $H/sitemap.xml
  chk robots        "200"         $H/robots.txt
  chk pay-result    "200"         $H/payment/result
  chk help-page     "200"         $H/help
  chk maturity-api  "200"         $H/api/v1/core/feature-maturity/
  chk tracker-anon  "401 403"     $H/api/v1/jobs/tracker/
  chk jobs-place    "200"         "$H/api/v1/jobs/?location=oman&page_size=1"
  chk salary-anon   "401 403"     "$H/api/v1/salary/benchmark/?role=x&location=y&experience_level=mid"
  chk ws-rashid     "403"         $H/ws/rashid/ --http1.1 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" -H "Origin: $H"
  local LIVE; LIVE=$(curl -s --max-time 20 $H/health/ | grep -o '"git_sha": *"[0-9a-f]*"' | grep -o '[0-9a-f]\{7,\}')
  if [ "${SHA:0:7}" = "${LIVE:0:7}" ]; then note "PASS health git_sha ${LIVE:0:7}"; else note "FAIL health git_sha ${LIVE:-none} (want ${SHA:0:7})"; FAILS=$((FAILS+1)); fi
  curl -s --max-time 20 $H/sitemap.xml | grep -q "<urlset" && note "PASS sitemap is XML" || { note "FAIL sitemap is not XML"; FAILS=$((FAILS+1)); }
  cd "$APP/backend" && source "$VENV/bin/activate"
  python manage.py shell -c "from apps.core.models import FeatureFlag as F;print('flags',{f.key:f.is_enabled for f in F.objects.filter(key__in=['native_quick_apply','entitlements_enforced','voice','voice_realtime'])})" | tee "$BK/flags.txt"
  if [ "$FAILS" -ne 0 ]; then
    stop "$FAILS live checks failed. To go back to ${PREV:0:7} run: bash /tmp/deploy-1212.sh undo"; return 1
  fi
  echo
  echo "================ DEPLOYED ================"
  echo "commit : $(git -C "$APP" rev-parse HEAD)"
  echo "backup : $BK"
  echo "prev   : ${PREV:0:7}"
  printf '%s\n' "${RESULTS[@]}"
  echo "MUST READ: native_quick_apply=True, entitlements_enforced=False, voice=False, voice_realtime=False."
  echo "Undo if needed: bash /tmp/deploy-1212.sh undo"
  grep -q "^SES_SNS_TOPIC_ARN=." "$APP/backend/.env" && echo "SES_SNS_TOPIC_ARN: set" || echo "TODO owner: set SES_SNS_TOPIC_ARN in .env (SES bounces are refused until then), then restart usam."
  return 0
}

case "${1:-}" in
  part1) if part1; then echo "PART 1 OK. Next: bash /tmp/deploy-1212.sh part2"; else echo "STOP in part 1. Nothing live was changed."; fi ;;
  part2) if part2; then echo "PART 2 OK. Next: bash /tmp/deploy-1212.sh part3"; else echo "STOP in part 2. The site was put back on the previous commit. Send the output to the Lead."; fi ;;
  part3) if part3; then echo "PART 3 OK. Deploy is done."; else echo "STOP in part 3. Send the output to the Lead."; fi ;;
  undo)  if undo; then echo "UNDO done."; else echo "STOP: undo could not read its state file."; fi ;;
  *) echo "STOP: say which part: part1, part2, part3 or undo" ;;
esac
