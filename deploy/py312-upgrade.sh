#!/usr/bin/env bash
# Python 3.12 upgrade for the E-Career server (Ubuntu 22.04). OWNER-RUN. See deploy/PYTHON312_UPGRADE.md.
#
# Run on the server as the user that owns /var/www/usam (that user needs sudo), from a quiet window:
#     bash /var/www/usam/deploy/py312-upgrade.sh
#
# What it does, in order (each step can be run again; finished steps are skipped):
#   1 checks     user, sudo, disk >= 4 GB, units exist, the site is healthy BEFORE we touch anything
#   2 backups    database dump, code archive, unit files, old venv path + pip freeze  -> /var/backups/usam-py312-<time>
#   3 python     python3.12 + venv + dev headers from the deadsnakes PPA (apt only adds packages)
#   4 venv       NEW venv /var/www/usam/venv312 (the old /var/www/usam/venv is never modified)
#   5 verify     manage.py check --deploy, migrate --plan (must plan nothing), collectstatic (same STATIC_ROOT)
#   6 switch     systemd drop-ins /etc/systemd/system/<unit>.service.d/py312.conf, daemon-reload, restart
#   7 smoke      health and edge checks; on ANY failure after step 6 the script rolls back by itself
#
# Rollback by hand (the script does this on failure): remove the four py312.conf drop-ins,
# systemctl daemon-reload, restart the four units. Nothing else was changed. No migration is applied.
#
# Never prints secrets: the database URL is read from the env file into a variable and passed to pg_dump only.
# There is no exit inside the steps: every failure goes through die().

set -u
set -o pipefail

APP_DIR="${APP_DIR:-/var/www/usam}"
BACKEND_DIR="$APP_DIR/backend"
OLD_VENV="${OLD_VENV:-$APP_DIR/venv}"
NEW_VENV="${NEW_VENV:-$APP_DIR/venv312}"
ENV_FILE="${ENV_FILE:-$BACKEND_DIR/.env}"
REQ_FILE="$BACKEND_DIR/requirements.txt"
UNITS=(usam daphne-usam celery-usam celery-beat-usam)
DROPIN_NAME="py312.conf"
MIN_FREE_KB=$((4 * 1024 * 1024))
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/usam-py312-$STAMP}"
LOG_FILE="${LOG_FILE:-/tmp/usam-py312-upgrade-$STAMP.log}"
SMOKE_HOST="${SMOKE_HOST:-jobs.usamif.com}"   # sent as Host header to the LOCAL nginx; the live site is not contacted
BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}"
DAPHNE_PORT="${DAPHNE_PORT:-8001}"

SWITCHED=0
ROLLING_BACK=0
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

say()  { printf '%s\n' "$*" | tee -a "$LOG_FILE"; }
step() { say ""; say "=== $* ==="; }

# ---------------------------------------------------------------- rollback and die
rollback() {
  ROLLING_BACK=1
  say ""
  say "!!! ROLLING BACK to the Python 3.10 venv ($OLD_VENV)"
  local u
  for u in "${UNITS[@]}"; do
    $SUDO rm -f "/etc/systemd/system/$u.service.d/$DROPIN_NAME"
    $SUDO rmdir "/etc/systemd/system/$u.service.d" 2>/dev/null || true
  done
  $SUDO systemctl daemon-reload
  for u in "${UNITS[@]}"; do
    $SUDO systemctl restart "$u" || say "WARN: restart of $u failed during rollback"
  done
  sleep 8
  if smoke_basic; then
    say "ROLLBACK DONE: the site answers on the old venv. Backups: $BACKUP_DIR. Log: $LOG_FILE"
  else
    say "STOP: ROLLBACK DONE BUT THE SITE DOES NOT ANSWER. Restore by hand from $BACKUP_DIR (see deploy/DEPLOY_RUNBOOK.md). Log: $LOG_FILE"
  fi
}

die() {
  say ""
  say "STOP: $*"
  if [ "$SWITCHED" -eq 1 ] && [ "$ROLLING_BACK" -eq 0 ]; then
    rollback
  else
    say "Nothing was switched. The old venv and the running services are untouched."
  fi
  say "Log: $LOG_FILE"
  exit 1
}

# ---------------------------------------------------------------- small helpers
http_code() {  # http_code <url> [extra curl args...]
  local url="$1"; shift
  curl -s -o /dev/null -m 15 -w '%{http_code}' "$@" "$url" 2>/dev/null || true
}

edge_code() {  # edge_code <path> : through the LOCAL nginx on 443, Host header set, no outside traffic
  curl -sk -o /dev/null -m 15 -w '%{http_code}' --resolve "$SMOKE_HOST:443:127.0.0.1" "https://$SMOKE_HOST$1" 2>/dev/null || true
}

smoke_basic() {  # used before the change, and after a rollback
  local u c
  for u in "${UNITS[@]}"; do
    systemctl is-active --quiet "$u" || { say "  unit not active: $u"; return 1; }
  done
  c="$(http_code "$BACKEND_URL/health/")"
  [ "$c" = "200" ] || { say "  gunicorn /health/ answered '$c' (want 200)"; return 1; }
  (exec 3<>"/dev/tcp/127.0.0.1/$DAPHNE_PORT") 2>/dev/null || { say "  daphne port $DAPHNE_PORT does not accept connections"; return 1; }
  return 0
}

env_value() {  # env_value NAME : value from the env file, never echoed by the caller
  local line
  line="$(grep -m1 "^$1=" "$ENV_FILE" 2>/dev/null || true)"
  line="${line#*=}"
  line="${line%\"}"; line="${line#\"}"
  line="${line%\'}"; line="${line#\'}"
  printf '%s' "$line"
}

run_manage() {  # run_manage <args...> with the NEW venv; settings come from the env file via the app config
  ( cd "$BACKEND_DIR" && DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings.production}" \
      "$NEW_VENV/bin/python" manage.py "$@" )
}

# ---------------------------------------------------------------- 1 checks
preflight() {
  step "1/7 checks"
  [ -d "$APP_DIR" ] || die "$APP_DIR does not exist. Run this on the server."
  [ -f "$REQ_FILE" ] || die "$REQ_FILE not found. Deploy the branch that has the 3.12 pin set first."
  [ -f "$ENV_FILE" ] || die "env file $ENV_FILE not found."
  [ -x "$OLD_VENV/bin/python" ] || die "old venv $OLD_VENV/bin/python not found."

  local owner me
  owner="$(stat -c %U "$APP_DIR")"
  me="$(id -un)"
  [ "$me" = "$owner" ] || die "run as the owner of $APP_DIR ($owner), not $me. Try: sudo -u $owner bash $0"
  if [ -n "$SUDO" ]; then
    $SUDO -n true 2>/dev/null || die "sudo needs a password or is missing for $me. Run 'sudo -v' first, then start this script again."
  fi
  command -v curl >/dev/null 2>&1 || die "curl is not installed."
  command -v pg_dump >/dev/null 2>&1 || die "pg_dump is not installed."
  command -v git >/dev/null 2>&1 || die "git is not installed."

  local lsb
  lsb="$(. /etc/os-release 2>/dev/null && printf '%s %s' "${ID:-?}" "${VERSION_ID:-?}")"
  say "OS: $lsb   old python: $("$OLD_VENV/bin/python" -V 2>&1)"
  case "$lsb" in
    "ubuntu 22.04"|"ubuntu 24.04") ;;
    *) die "this script is written for Ubuntu 22.04 (or 24.04). Found: $lsb" ;;
  esac

  local path free_kb
  for path in "$APP_DIR" /var/backups /tmp; do
    [ -d "$path" ] || continue
    free_kb="$(df -Pk "$path" | awk 'NR==2 {print $4}')"
    say "free on $path: $((free_kb / 1024)) MB"
    [ "$free_kb" -ge "$MIN_FREE_KB" ] || die "less than 4 GB free on $path ($((free_kb / 1024)) MB)."
  done

  local u
  for u in "${UNITS[@]}"; do
    systemctl cat "$u" >/dev/null 2>&1 || die "systemd unit '$u' not found. Check names: systemctl list-units 'usam*' 'daphne*' 'celery*'"
    systemctl is-active --quiet "$u" || die "unit '$u' is not active now. Fix that first; this script only starts from a healthy site."
  done
  smoke_basic || die "the site is not healthy BEFORE the upgrade (see lines above). Nothing was changed."
  say "checks passed: all four units active, health 200, daphne port open"
}

# ---------------------------------------------------------------- 2 backups
backups() {
  step "2/7 backups -> $BACKUP_DIR"
  $SUDO mkdir -p "$BACKUP_DIR" || die "cannot create $BACKUP_DIR"
  $SUDO chown "$(id -un)":"$(id -gn)" "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR"

  # venv path name and what is installed now (so the old state can be rebuilt)
  {
    echo "old_venv=$OLD_VENV"
    echo "old_venv_real=$(readlink -f "$OLD_VENV")"
    echo "old_python=$("$OLD_VENV/bin/python" -V 2>&1)"
    echo "new_venv=$NEW_VENV"
    echo "code_commit=$(git -C "$APP_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
  } > "$BACKUP_DIR/venv-and-commit.txt"
  "$OLD_VENV/bin/python" -m pip freeze > "$BACKUP_DIR/old-venv-freeze.txt" 2>/dev/null || say "WARN: could not save pip freeze of the old venv"

  # unit files as they are now
  local u
  for u in "${UNITS[@]}"; do
    systemctl cat "$u" > "$BACKUP_DIR/unit-$u.txt" 2>/dev/null || true
  done

  # database dump, same pattern as deploy/DEPLOY_RUNBOOK.md section 1 (custom format), URL never printed
  local dburl dump
  dburl="$(env_value DATABASE_URL)"
  [ -n "$dburl" ] || die "DATABASE_URL not found in $ENV_FILE (cannot take the database dump)."
  dump="$BACKUP_DIR/usam-db.dump"
  if ! pg_dump "$dburl" -Fc -f "$dump" 2>>"$LOG_FILE"; then
    unset dburl
    die "pg_dump failed. No dump, so no upgrade."
  fi
  unset dburl
  [ -s "$dump" ] || die "the database dump is empty."
  pg_restore -l "$dump" >/dev/null 2>&1 || die "the database dump does not read back (pg_restore -l failed)."
  chmod 600 "$dump"
  say "database dump: $(du -h "$dump" | cut -f1)  $dump"

  # code archive: backend + deploy, without secrets, venvs, media, static, caches
  tar czf "$BACKUP_DIR/code.tgz" -C "$APP_DIR" \
    --exclude='.env' --exclude='*.env' --exclude='venv' --exclude='venv312' --exclude='__pycache__' \
    --exclude='media' --exclude='staticfiles' --exclude='node_modules' --exclude='private_exports' \
    backend deploy 2>>"$LOG_FILE" || die "code archive failed."
  say "code archive: $(du -h "$BACKUP_DIR/code.tgz" | cut -f1)"
  say "NOTE: the env file is not copied (it holds secrets); it is not changed by this script."
}

# ---------------------------------------------------------------- 3 python
install_python() {
  step "3/7 python3.12 from the deadsnakes PPA"
  if command -v python3.12 >/dev/null 2>&1 && python3.12 -c 'import venv, ensurepip, sysconfig, os; assert os.path.exists(sysconfig.get_paths()["include"] + "/Python.h")' 2>/dev/null; then
    say "python3.12 with venv and headers is already installed: $(python3.12 -V)"
    return 0
  fi
  export DEBIAN_FRONTEND=noninteractive
  $SUDO apt-get update -y >>"$LOG_FILE" 2>&1 || die "apt-get update failed (see $LOG_FILE)."
  $SUDO apt-get install -y software-properties-common >>"$LOG_FILE" 2>&1 || die "could not install software-properties-common."
  if [ "$(. /etc/os-release && echo "$VERSION_ID")" = "22.04" ]; then
    $SUDO add-apt-repository -y ppa:deadsnakes/ppa >>"$LOG_FILE" 2>&1 || die "could not add ppa:deadsnakes/ppa."
    $SUDO apt-get update -y >>"$LOG_FILE" 2>&1 || die "apt-get update failed after adding the PPA."
  fi
  $SUDO apt-get install -y python3.12 python3.12-venv python3.12-dev build-essential libpq-dev >>"$LOG_FILE" 2>&1 \
    || die "could not install python3.12 packages (see $LOG_FILE)."
  command -v python3.12 >/dev/null 2>&1 || die "python3.12 is still missing after install."
  say "installed: $(python3.12 -V). The system python3 is not changed."
}

# ---------------------------------------------------------------- 4 venv
build_venv() {
  step "4/7 new venv $NEW_VENV"
  local want have
  want="$(sha256sum "$REQ_FILE" | cut -d' ' -f1)"
  have="$(cat "$NEW_VENV/.py312-requirements.sha256" 2>/dev/null || true)"
  if [ -x "$NEW_VENV/bin/python" ] && [ "$have" = "$want" ]; then
    say "venv already built from this requirements.txt: skipped"
    return 0
  fi
  if [ -d "$NEW_VENV" ] && [ ! -x "$NEW_VENV/bin/python" ]; then
    die "$NEW_VENV exists but is not a working venv. Move it aside (mv $NEW_VENV $NEW_VENV.bad-$STAMP) and run again."
  fi
  if [ ! -x "$NEW_VENV/bin/python" ]; then
    python3.12 -m venv "$NEW_VENV" || die "python3.12 -m venv failed."
  fi
  export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_INPUT=1
  "$NEW_VENV/bin/python" -m pip install --upgrade pip wheel >>"$LOG_FILE" 2>&1 || die "pip upgrade failed (see $LOG_FILE)."
  say "installing requirements (torch and docling are large; this takes several minutes) ..."
  if ! "$NEW_VENV/bin/python" -m pip install -r "$REQ_FILE" gunicorn >>"$LOG_FILE" 2>&1; then
    say "last lines of the pip log:"; tail -n 25 "$LOG_FILE"
    die "pip install failed. The old venv is untouched and the site is still up. Send the log above."
  fi
  "$NEW_VENV/bin/python" -m pip check > "$BACKUP_DIR/new-venv-pip-check.txt" 2>&1 || true
  "$OLD_VENV/bin/python" -m pip check > "$BACKUP_DIR/old-venv-pip-check.txt" 2>&1 || true
  say "pip check lines: old venv $(wc -l < "$BACKUP_DIR/old-venv-pip-check.txt"), new venv $(wc -l < "$BACKUP_DIR/new-venv-pip-check.txt") (saved in $BACKUP_DIR; compare them)"
  printf '%s\n' "$want" > "$NEW_VENV/.py312-requirements.sha256"
  say "venv built: $("$NEW_VENV/bin/python" -V)"
}

# ---------------------------------------------------------------- 5 verify with the new interpreter (no service change)
verify_new_venv() {
  step "5/7 verify with the new interpreter (services still on 3.10)"
  run_manage check --deploy >>"$LOG_FILE" 2>&1 || { tail -n 30 "$LOG_FILE"; die "manage.py check --deploy failed on 3.12."; }
  say "check --deploy: no errors (warnings are in the log; compare with the old venv)"

  local plan
  plan="$(run_manage migrate --plan 2>>"$LOG_FILE")" || die "migrate --plan failed on 3.12."
  printf '%s\n' "$plan" >> "$LOG_FILE"
  if ! printf '%s' "$plan" | grep -q 'No planned migration operations'; then
    say "$plan" | head -n 20
    die "migrate --plan lists migrations. This upgrade must apply none: deploy the code release first."
  fi
  say "migrate --plan: nothing to apply"

  run_manage collectstatic --noinput >>"$LOG_FILE" 2>&1 || die "collectstatic failed on 3.12."
  say "collectstatic: done into the existing STATIC_ROOT (no --clear)"
}

# ---------------------------------------------------------------- 6 switch
unit_fragment() { systemctl show -p FragmentPath --value "$1"; }

write_dropin() {  # write_dropin <unit>
  local u="$1" frag exec_line env_line dir tmp
  frag="$(unit_fragment "$u")"
  [ -n "$frag" ] && [ -f "$frag" ] || die "cannot find the unit file of $u."
  exec_line="$(grep -m1 '^ExecStart=' "$frag" || true)"
  [ -n "$exec_line" ] || die "$u has no ExecStart= line in $frag."
  case "$exec_line" in
    *'\') die "ExecStart of $u spans several lines; switch it by hand (see deploy/PYTHON312_UPGRADE.md section 4)." ;;
  esac
  case "$exec_line" in
    *"$OLD_VENV/"*) ;;
    *) die "ExecStart of $u does not use $OLD_VENV/ : '${exec_line%% *}'. Switch it by hand." ;;
  esac
  exec_line="${exec_line//$OLD_VENV\//$NEW_VENV/}"
  env_line="$(grep -m1 '^Environment="PATH=' "$frag" || true)"
  env_line="${env_line//$OLD_VENV\//$NEW_VENV/}"

  dir="/etc/systemd/system/$u.service.d"
  tmp="$(mktemp)"
  {
    echo "# Written by deploy/py312-upgrade.sh at $STAMP. Remove this file, daemon-reload and restart to go back to Python 3.10."
    echo "[Service]"
    [ -n "$env_line" ] && echo "$env_line"
    echo "ExecStart="
    echo "$exec_line"
  } > "$tmp"
  $SUDO mkdir -p "$dir" || die "cannot create $dir"
  $SUDO install -m 644 -o root -g root "$tmp" "$dir/$DROPIN_NAME" || die "cannot write $dir/$DROPIN_NAME"
  rm -f "$tmp"
  say "drop-in written: $dir/$DROPIN_NAME"
}

switch_units() {
  step "6/7 switch the four units to $NEW_VENV"
  local u
  # Build all four in memory first so a parse problem stops BEFORE anything is changed.
  for u in "${UNITS[@]}"; do
    local frag line
    frag="$(unit_fragment "$u")"
    line="$(grep -m1 '^ExecStart=' "$frag" || true)"
    [ -n "$line" ] || die "$u has no ExecStart= line."
    case "$line" in *"$OLD_VENV/"*|*"$NEW_VENV/"*) ;; *) die "ExecStart of $u does not use $OLD_VENV/. Switch it by hand." ;; esac
  done

  SWITCHED=1   # from here on a failure rolls back by itself
  for u in "${UNITS[@]}"; do write_dropin "$u"; done
  $SUDO systemctl daemon-reload || die "daemon-reload failed."
  for u in "${UNITS[@]}"; do
    systemctl show -p ExecStart "$u" | grep -q "$NEW_VENV" || die "$u does not show $NEW_VENV in ExecStart after daemon-reload."
  done
  say "all four ExecStart lines now point at $NEW_VENV"

  for u in "${UNITS[@]}"; do
    say "restarting $u ..."
    $SUDO systemctl restart "$u" || die "restart of $u failed."
    sleep 5
    systemctl is-active --quiet "$u" || die "$u is not active after restart."
  done
}

# ---------------------------------------------------------------- 7 smoke
smoke_full() {
  step "7/7 smoke checks"
  sleep 10
  local u pid exe restarts c
  for u in "${UNITS[@]}"; do
    systemctl is-active --quiet "$u" || die "$u is not active."
    restarts="$(systemctl show -p NRestarts --value "$u" 2>/dev/null || echo 0)"
    [ "${restarts:-0}" = "0" ] || die "$u restarted by itself $restarts time(s) since the switch."
    pid="$(systemctl show -p MainPID --value "$u")"
    exe="$(readlink "/proc/$pid/exe" 2>/dev/null || true)"
    case "$exe" in
      *python3.12*) say "  $u: running $exe" ;;
      *) die "$u does not run python3.12 (found '$exe')." ;;
    esac
  done

  c="$(http_code "$BACKEND_URL/health/")";                     [ "$c" = "200" ] || die "gunicorn /health/ answered '$c' (want 200)."
  say "  gunicorn /health/ = 200"
  (exec 3<>"/dev/tcp/127.0.0.1/$DAPHNE_PORT") 2>/dev/null || die "daphne port $DAPHNE_PORT does not accept connections."
  say "  daphne port $DAPHNE_PORT open"

  # edge checks through the local nginx (same checks as deploy/DEPLOY_RUNBOOK.md section 5)
  c="$(edge_code /health/)";            [ "$c" = "200" ] || die "edge /health/ answered '$c' (want 200)."
  say "  edge /health/ = 200"
  c="$(edge_code /api/v1/jobs/)";       [ "$c" = "200" ] || die "edge /api/v1/jobs/ answered '$c' (want 200)."
  say "  edge /api/v1/jobs/ = 200"
  c="$(edge_code /api/docs/)";          [ "$c" != "200" ] || die "/api/docs/ answered 200 while logged out (must be locked)."
  say "  edge /api/docs/ = $c (not 200, good)"
  c="$(edge_code /openapi.yaml)";       [ "$c" = "404" ] || die "/openapi.yaml answered '$c' (want 404)."
  say "  edge /openapi.yaml = 404"
  c="$(edge_code /admin/login/)";       case "$c" in 200|302) ;; *) die "/admin/login/ answered '$c' (want 200 or 302)." ;; esac
  say "  edge /admin/login/ = $c"

  # the worker and beat must show no traceback since the restart
  for u in celery-usam celery-beat-usam usam daphne-usam; do
    if journalctl -u "$u" --since "-2min" --no-pager 2>/dev/null | grep -q 'Traceback (most recent call last)'; then
      die "$u logged a traceback since the switch (journalctl -u $u -n 60)."
    fi
  done
  say "  no tracebacks in the four unit logs (last 2 minutes)"
}

# ---------------------------------------------------------------- main
main() {
  : > "$LOG_FILE" || { echo "STOP: cannot write $LOG_FILE"; return 1; }
  chmod 600 "$LOG_FILE"
  say "Python 3.12 upgrade started $STAMP. Log: $LOG_FILE"
  preflight
  backups
  install_python
  build_venv
  verify_new_venv
  switch_units
  smoke_full
  say ""
  say "DONE: all four units run on Python 3.12 ($NEW_VENV)."
  say "Keep $OLD_VENV for at least a week. Rollback: remove the four $DROPIN_NAME drop-ins, daemon-reload, restart."
  say "Backups: $BACKUP_DIR"
}

main "$@"
