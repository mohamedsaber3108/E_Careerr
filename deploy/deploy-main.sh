#!/bin/bash
# E-Career deploy: main (release PR 156) = admin speed fix, staff passkeys, card retry (off), MPGS test checkout.
# On top of 0ad11d6. Same safe steps as before. Payments stay OFF.
# Run on the server as ubuntu:  bash /tmp/deploy-main.sh
# Prints no secret values. Stops on the first error. Rolls code + frontend + nginx back if a later step fails.
set -uo pipefail
SHA=7c884d8060a9ee49e427090ae8fb38a195217e75
APP=/var/www/usam
VENV=$APP/venv
SITE=/etc/nginx/sites-enabled/usam
SNIP=/etc/nginx/snippets/usam-batch5.conf
STAMP=$(date +%Y%m%d-%H%M)
BK=/var/backups/usam-$STAMP
export DJANGO_SETTINGS_MODULE=config.settings.production
RESULTS=()
note(){ RESULTS+=("$1"); echo ">>> $1"; }
die(){ echo "STOP: $1"; printf '%s\n' "${RESULTS[@]}"; exit 1; }

# 1. disk space
FREE_MB=$(df -Pm / | awk 'NR==2{print $4}')
[ "$FREE_MB" -gt 4000 ] || die "only ${FREE_MB} MB free on /; need 4000 MB (pip + build)"

# 2. backups: database, code + .env, media, nginx site
sudo mkdir -p "$BK" && sudo chown ubuntu: "$BK" && chmod 700 "$BK" || die "cannot create $BK"
cd "$APP" || die "no $APP"
PREV=$(git rev-parse HEAD); echo "$PREV" > "$BK/PREV_SHA.txt"
source "$VENV/bin/activate"
cd "$APP/backend"
python manage.py shell -c "import os,subprocess;from django.conf import settings as s;d=s.DATABASES['default'];e=dict(os.environ,PGPASSWORD=str(d['PASSWORD']));rc=subprocess.run(['pg_dump','-Fc','-h',d['HOST'] or 'localhost','-p',str(d['PORT'] or 5432),'-U',d['USER'],'-f','$BK/db.dump',d['NAME']],env=e).returncode;raise SystemExit(rc)" || die "pg_dump failed"
[ -s "$BK/db.dump" ] || die "db.dump is empty"
note "backup db: $BK/db.dump ($(du -h "$BK/db.dump" | cut -f1))"
tar czf "$BK/code.tgz" -C "$APP" --exclude=node_modules --exclude=venv --exclude='frontend/dist-*' --exclude=.git --exclude=media . || die "code tarball failed"
[ -d "$APP/media" ] && { tar czf "$BK/media.tgz" -C "$APP" media || die "media tarball failed"; }
sudo cp "$SITE" "$BK/nginx-site.bak" || die "cannot back up $SITE"
note "backup code+.env+media+nginx: $BK"

# 3. env names (values never printed); safe defaults are added only when the name is missing
ENVF=$APP/backend/.env
for k in SECRET_KEY ALLOWED_HOSTS DATABASE_URL FIELD_ENCRYPTION_KEY; do
  grep -q "^$k=." "$ENVF" || die "required $k missing in .env"
done
addenv(){ grep -q "^$1=" "$ENVF" || { echo "$1=$2" >> "$ENVF"; note "env added: $1 (default)"; }; }
addenv NUM_PROXIES 1
addenv PRIVATE_MEDIA_ROOT $APP/backend/private_media
addenv CONTACT_RETENTION_DAYS 365
addenv INTERVIEW_AUDIO_MAX_BYTES 10485760
addenv INTERVIEW_AUDIO_MAX_SECONDS 300
addenv INTERVIEW_AUDIO_DELETE_AFTER_TRANSCRIPTION true
for k in PAYMENTS_ENABLED ALEXBANK_ALLOW_MOCK PAYMENTS_USE_MOCK AI_USE_MOCK EMAIL_USE_MOCK; do
  grep -qiE "^$k=(1|true|yes|on)" "$ENVF" && die "$k is on in .env; turn it off first"
done
note "env check: ok"

# 4. code
cd "$APP"
git fetch -q origin --tags || die "git fetch failed"
git checkout -q --detach "$SHA" || die "cannot check out $SHA"
[ "$(git rev-parse HEAD)" = "$SHA" ] || die "HEAD is not $SHA"
note "code: $(git rev-parse --short HEAD) (was ${PREV:0:7})"

# frontend folder must be a symlink so rollback is one command
if [ -e "$APP/frontend/dist" ] && [ ! -L "$APP/frontend/dist" ]; then
  mv "$APP/frontend/dist" "$APP/frontend/dist-prev-$STAMP" && ln -s "$APP/frontend/dist-prev-$STAMP" "$APP/frontend/dist" || die "cannot turn dist into a symlink"
fi
PREV_DIST=$(readlink -f "$APP/frontend/dist" 2>/dev/null || echo ""); echo "$PREV_DIST" > "$BK/PREV_DIST.txt"

rollback(){
  echo "!!! ROLLBACK to ${PREV:0:7}"
  cd "$APP" && git checkout -q --detach "$PREV"
  [ -n "$PREV_DIST" ] && ln -sfn "$PREV_DIST" "$APP/frontend/dist"
  sudo cp "$BK/nginx-site.bak" "$SITE"
  sudo nginx -t && sudo systemctl reload nginx
  source "$VENV/bin/activate" && pip install -q -r "$APP/backend/requirements.txt" > /dev/null 2>&1
  sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
  echo "Code, packages, frontend and nginx are back on ${PREV:0:7}. New database tables stay (additive; old code ignores them)."
  echo "Restore the database ONLY if data is damaged (overwrites everything since the backup):"
  echo "  pg_restore --clean --if-exists -d <database> $BK/db.dump"
  printf '%s\n' "${RESULTS[@]}"; exit 1
}

# 5. python packages
pip install -q -r "$APP/backend/requirements.txt" > "$BK/pip.txt" 2>&1 || { tail -20 "$BK/pip.txt"; rollback; }
note "pip: $(python -c 'import django;print("Django",django.get_version())')"

# 6. private folder
sudo install -d -o ubuntu -g ubuntu -m 700 "$APP/backend/private_media" || rollback
sudo -u ubuntu mkdir -p "$APP/backend/private_exports" && chmod 700 "$APP/backend/private_exports"

# 7. checks before touching the database
cd "$APP/backend"
python manage.py preflight_env || rollback
python manage.py migrate --plan -v 2 > "$BK/migrate-plan.txt" 2>&1 || rollback
if grep -qiE "Delete model|Remove field|Remove constraint|Remove index|Rename" "$BK/migrate-plan.txt"; then
  echo "plan has a delete or rename:"; grep -iE "Delete model|Remove field|Remove constraint|Remove index|Rename" "$BK/migrate-plan.txt"; rollback
fi
note "migrate plan: $(grep -cE '^ *[a-z_]+\.[0-9]{4}' "$BK/migrate-plan.txt") migrations, none destructive"

# 8. database, static files, deploy check
python manage.py migrate --noinput || rollback
python manage.py makemigrations --check --dry-run > /dev/null || rollback
python manage.py collectstatic --noinput > /dev/null || rollback
python manage.py check --deploy --fail-level ERROR > "$BK/check-deploy.txt" 2>&1 || { tail -20 "$BK/check-deploy.txt"; rollback; }
note "migrate, collectstatic, check --deploy: ok"

# 9. frontend: new folder, switch by symlink
cd "$APP/frontend"
npm ci --no-audit --no-fund > "$BK/npm-ci.txt" 2>&1 || rollback
NODE_OPTIONS=--max-old-space-size=3072 npx vite build --outDir "dist-$STAMP" > "$BK/build.txt" 2>&1 || rollback
[ -f "dist-$STAMP/index.html" ] || rollback
ln -sfn "$APP/frontend/dist-$STAMP" "$APP/frontend/dist"
note "frontend: dist -> dist-$STAMP"

# 10. nginx: 10 MB upload cap + old public CV folders closed (one include line)
if [ ! -f "$SNIP" ]; then
  sudo tee "$SNIP" > /dev/null <<'EOF'
# Batch 5. Remove the include line in sites-enabled/usam to undo.
location ^~ /media/cvs/ { return 404; }
location ^~ /media/application_cvs/ { return 404; }
location ^~ /media/company_claim_documents/ { return 404; }
location ^~ /media/student_evidence/ { return 404; }
EOF
  sudo grep -q "client_max_body_size" "$SITE" || echo "client_max_body_size 10m;" | sudo tee -a "$SNIP" > /dev/null
fi
if ! sudo grep -q "usam-batch5.conf" "$SITE"; then
  sudo sed -i "0,/location \/ws\//s||include $SNIP;\n    location /ws/|" "$SITE" || rollback
fi
sudo nginx -t || rollback
sudo systemctl reload nginx
sudo grep -q "X-Forwarded-For" "$SITE" && note "nginx: X-Forwarded-For present" || note "WARN nginx: no X-Forwarded-For line; send this line to the Lead"
note "nginx: include $SNIP active"

# 11. restart every service
sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
sleep 12
for s in usam daphne-usam celery-usam celery-beat-usam nginx; do
  systemctl is-active --quiet $s || { journalctl -u $s -n 30 --no-pager; rollback; }
done
note "services active: usam daphne-usam celery-usam celery-beat-usam nginx"

# 12. search index rebuild (visible jobs only); a failure is reported, not fatal
cd "$APP/backend"
python manage.py reindex_jobs_visibility --apply > "$BK/reindex.txt" 2>&1 && note "search index: rebuilt" || note "WARN search index: see $BK/reindex.txt"

# 12b. owner order: every admin console works. Switch on the admin-only console pages (audited flag rows).
python manage.py shell -c "from apps.core.models import FeatureFlag as F;from apps.core.audit import record;[F.objects.update_or_create(key=k,defaults={'is_enabled':True}) for k in ['cms_console','analytics_console','security_console','admin_saved_views']];record(action='flags.admin_consoles_on',target='deploy',reason='owner order: Django admin is the only admin');print('admin consoles on')" && note "admin consoles: on" || note "WARN admin consoles: flags not set"

# 13. smoke checks
FAILS=0
chk(){ local name=$1 want=$2 url=$3; shift 3
  local code; code=$(curl -s -o /dev/null -w "%{http_code}" --max-time 20 "$@" "$url")
  if [[ " $want " == *" $code "* ]]; then note "PASS $name $code"; else note "FAIL $name $code (want $want)"; FAILS=$((FAILS+1)); fi; }
H=https://jobs.usamif.com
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
chk favicon-ico   "200"         "$H/favicon.ico?v=2"
chk manifest      "200"         "$H/manifest.json?v=2"
chk apple-icon    "200"         "$H/apple-touch-icon.png?v=2"
chk og-image-v2   "200"         $H/og-image-v2.png
chk email-logo    "200"         "$H/brand/usam-jobs-email-logo.png?v=2"
chk admin-login   "200"         $H/admin/login/
chk admin-anon    "302"         $H/admin/
chk console-redir "302"         $H/admin/console
chk admin-css     "200"         $H/static/admin_brand/admin.css
chk admin-lang-ar "200"         $H/admin/login/ -H "Accept-Language: ar"
chk passkey-js    "200"         $H/static/admin_brand/webauthn.js
chk pay-result    "200"         $H/payment/result
chk mpgs-return   "401 403 503" $H/api/v1/payments/mpgs/return/
chk ws-rashid     "403"         $H/ws/rashid/ --http1.1 -H "Connection: Upgrade" -H "Upgrade: websocket" -H "Sec-WebSocket-Version: 13" -H "Sec-WebSocket-Key: $(openssl rand -base64 16)" -H "Origin: $H"
[ "$FAILS" -eq 0 ] || rollback

# 14. read-only reports (they change nothing)
python manage.py direct_apply_gate > "$BK/direct-apply-gate.txt" 2>&1; note "direct apply gate: $(tail -1 "$BK/direct-apply-gate.txt")"
python manage.py pending_ai_drafts > "$BK/ai-drafts.txt" 2>&1; note "AI drafts: see $BK/ai-drafts.txt"
python manage.py private_media_plan > "$BK/media-plan.txt" 2>&1; note "private media plan: see $BK/media-plan.txt"
python manage.py shell -c "from apps.core.models import FeatureFlag as F;d={f.key:f.is_enabled for f in F.objects.filter(key__in=['native_quick_apply','entitlements_enforced'])};print('flags',d)" | tee "$BK/flags.txt"
python manage.py shell -c "from apps.jobs.models import Source;print('comeet sources',Source.objects.filter(ats_platform__iexact='comeet').count())"

echo
echo "================ DEPLOYED ================"
echo "commit : $(cd "$APP" && git rev-parse HEAD)"
echo "backup : $BK"
echo "prev   : ${PREV:0:7}  dist: $PREV_DIST"
printf '%s\n' "${RESULTS[@]}"
echo "MUST READ: flags native_quick_apply=True and entitlements_enforced=False; comeet sources 0."
