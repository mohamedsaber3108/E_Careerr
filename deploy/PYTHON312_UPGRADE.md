# Python 3.12 upgrade (server venv)

Why: the server venv runs Python 3.10. That blocks Pillow 13 (security fixes) and the tier 4/5 AI scraping runners, which need 3.11+.

Approach: build a second venv, `/var/www/usam/venv312`, next to `/var/www/usam/venv`. Verify it. Switch the four systemd units to it with drop-in files. Rollback is removing the drop-ins. The old venv is never modified or removed.

Prepared, not run. Nothing here has been executed on the server. Check real unit names first: `systemctl list-units 'usam*' 'daphne*' 'celery*'`. The deploy docs assume Ubuntu 22.04 (`DEPLOY_GUIDE.md`, `deploy/ec2-setup.sh`), whose distro Python is 3.10. Confirm with `lsb_release -a`.

Run as the user that owns `/var/www/usam` (`stat -c %U /var/www/usam`). The unit files in `deploy/` use `User=ubuntu`; use `sudo -u <owner>` if that differs.

## 1. Install Python 3.12

Ubuntu 22.04 has no python3.12 in its main archive. Use the deadsnakes PPA. This only adds packages and does not change the system `python3`.

```
sudo apt-get update
sudo apt-get install -y software-properties-common
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt-get update
sudo apt-get install -y python3.12 python3.12-venv python3.12-dev build-essential libpq-dev
python3.12 --version
```

On Ubuntu 24.04, python3.12 is the distro package: skip the PPA lines.

## 2. Build the new venv

```
python3.12 -m venv /var/www/usam/venv312
/var/www/usam/venv312/bin/pip install --upgrade pip
/var/www/usam/venv312/bin/pip install -r /var/www/usam/backend/requirements/production.txt
/var/www/usam/venv312/bin/pip install gunicorn daphne
/var/www/usam/venv312/bin/pip check
```

If a wheel fails to build, stop and report the package name. The old venv is untouched, so nothing is down.

Optional, before the switch: if you want Pillow 13 now, change the pin in `backend/requirements/` in a normal PR and deploy that. See section 7.

## 3. Verify with the new interpreter (no service change yet)

```
cd /var/www/usam/backend
set -a; . ./.env; set +a
export DJANGO_SETTINGS_MODULE=config.settings.production
/var/www/usam/venv312/bin/python manage.py check --deploy
/var/www/usam/venv312/bin/python manage.py migrate --plan
```

`check --deploy` must report no errors. Compare its warnings with the same command run from `/var/www/usam/venv/bin/python`. `migrate --plan` must list the same migrations as the old venv (it only reads, it applies nothing). Do not run `migrate` itself in this step.

## 4. Switch the four systemd units with drop-ins

Units: `usam`, `daphne-usam`, `celery-usam`, `celery-beat-usam`. Change only the venv path in `ExecStart` (and in `PATH` if the unit sets it). Drop-in files leave the original unit files as they are.

For each unit, print the current command first:

```
systemctl cat usam daphne-usam celery-usam celery-beat-usam
```

Create the drop-in with `sudo systemctl edit <unit>`, or write `/etc/systemd/system/<unit>.service.d/venv312.conf` yourself. A drop-in must first clear `ExecStart=` and then set the full line again. Copy the line from `systemctl cat` and change only `/var/www/usam/venv/` to `/var/www/usam/venv312/`. Keep every other argument as it is.

Example for daphne (matches `deploy/daphne.service`):

```
[Service]
Environment="PATH=/var/www/usam/venv312/bin"
ExecStart=
ExecStart=/var/www/usam/venv312/bin/daphne -b 127.0.0.1 -p 8001 config.asgi:application
```

Do the same for the other three. Examples of the lines to change: the gunicorn line in `usam` (`/var/www/usam/venv/bin/gunicorn ...`), the celery worker line (`/var/www/usam/venv/bin/celery -A config worker ...`), the beat line (`/var/www/usam/venv/bin/celery -A config beat ...`). Use the real lines from `systemctl cat`, not these.

Then:

```
sudo systemctl daemon-reload
sudo systemctl show -p ExecStart usam daphne-usam celery-usam celery-beat-usam
```

Every ExecStart shown must contain `venv312`.

## 5. Restart and smoke checks

Use a quiet period. Restart one unit at a time and check each.

```
sudo systemctl restart usam
sudo systemctl restart daphne-usam
sudo systemctl restart celery-usam
sudo systemctl restart celery-beat-usam
sudo systemctl status usam daphne-usam celery-usam celery-beat-usam --no-pager
```

Checks (health URL and ports per `deploy/DEPLOY_RUNBOOK.md`):

```
curl -fsS http://127.0.0.1:8000/api/health/
journalctl -u usam -n 30 --no-pager
journalctl -u daphne-usam -n 30 --no-pager
journalctl -u celery-usam -n 30 --no-pager
journalctl -u celery-beat-usam -n 30 --no-pager
sudo systemctl show -p MainPID celery-usam
```

Expected: all four units active, no tracebacks or import errors, health returns 200, a websocket connection through nginx opens, the celery worker logs `ready` and beat logs scheduler start. Confirm the running interpreter: `readlink /proc/<MainPID>/exe` should end in `python3.12`.

## 6. Rollback

Remove the drop-ins and restart. The old venv is still in place.

```
sudo rm /etc/systemd/system/usam.service.d/venv312.conf
sudo rm /etc/systemd/system/daphne-usam.service.d/venv312.conf
sudo rm /etc/systemd/system/celery-usam.service.d/venv312.conf
sudo rm /etc/systemd/system/celery-beat-usam.service.d/venv312.conf
sudo systemctl daemon-reload
sudo systemctl restart usam daphne-usam celery-usam celery-beat-usam
```

If you made the drop-ins with `systemctl edit`, the file name is `override.conf` instead. Only those drop-in files are removed. No venv, data or migration is touched. Keep `venv` for at least a week, then decide separately whether to retire it.

Note: if a migration was applied while on 3.12, rolling back the interpreter does not roll back the database. This procedure applies no migrations, so none is expected.

## 7. After the switch

- Pillow can move to 13.0.0 (security fixes). Change the pin in `backend/requirements/` in a normal PR, install into `venv312`, and restart.
- The tier 4/5 AI scraping runners (need Python 3.11+) can run from the main venv (`venv312`). No separate interpreter is needed for them.
- Update `deploy/ec2-setup.sh` and the unit files in `deploy/` to use `venv312` once the switch is stable (a follow-up PR).
- Repo guard: `backend/tests/unit/test_python312_compat.py` fails if first-party code imports modules removed in 3.12 (distutils, imp, asynchat, asyncore, smtpd) or uses a few removed stdlib names. It scans only our code. Dependencies are covered by step 3.

## 8. One script instead of steps 1 to 6

`deploy/py312-upgrade.sh` does steps 1 to 6 and the smoke checks, with backups (database dump, code archive, unit files, old pip freeze) in `/var/backups/usam-py312-<time>` and an automatic rollback (drop-ins removed, daemon-reload, restart) if anything fails after the switch. Run it as the owner of `/var/www/usam`: `bash /var/www/usam/deploy/py312-upgrade.sh`. The drop-in file is `py312.conf` (not `venv312.conf` as in section 4). It installs from `backend/requirements.txt`.

Pin audit (2026-12-08, Python 3.12.16): no pin in `backend/requirements.txt` had to change. Each pinned package resolves and installs on 3.12 as pinned (Django 4.2.30, Pillow 11.3.0, psycopg2-binary 2.9.9, celery 5.3.4, channels 4.0.0, daphne 4.0.0, docling 2.31.0, torch 2.13.0+cpu, and the rest). `django-allauth` and `pyclamd` publish no wheel but are pure Python and build without a compiler. `bertopic 0.16.4` pulls `hdbscan`, `umap-learn` and `plotly`; on x86_64 `hdbscan 0.8.44` has a cp312 wheel (checked), on other CPUs it builds from source and needs `build-essential` (step 1 of the script installs it).
