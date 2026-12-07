"""Read-only deploy preflight: is the environment complete enough for production to start?

    python manage.py preflight_env

Prints one line per required name: OK, MISSING or WEAK (names only, never values), then the mock-provider check.
Exit code 1 when anything is MISSING or a mock provider is selected; 0 otherwise (WEAK only warns, exactly like the
startup check). It reads the environment the same way the settings do and writes nothing. Run it in the deploy
block before restarting gunicorn, with the same environment the service will use.
"""
from django.core.management.base import BaseCommand

from apps.core import startup_checks as sc


class Command(BaseCommand):
    help = "Print OK/MISSING/WEAK for each required production environment name (never values). Exit 1 on MISSING."

    def handle(self, *args, **options):
        status = sc.env_status()
        width = max(len(n) for n in status)
        for name, st in status.items():
            line = f"{name.ljust(width)}  {st}"
            writer = self.stdout if st == sc.OK else self.stderr
            writer.write(line)

        mock = [k.split("=")[0] for k in sc.mock_switches_on()]
        if mock:
            self.stderr.write(f"{'MOCK_PROVIDER'.ljust(width)}  REFUSED ({', '.join(mock)})")
        else:
            self.stdout.write(f"{'MOCK_PROVIDER'.ljust(width)}  OK")

        failed = [n for n, st in status.items() if st == sc.MISSING]
        weak = [n for n, st in status.items() if st == sc.WEAK]
        if failed or mock:
            self.stderr.write("PREFLIGHT FAILED: do not restart the service.")
            raise SystemExit(1)
        if weak:
            self.stdout.write("PREFLIGHT OK with warnings: " + ", ".join(weak) + " is weak.")
        else:
            self.stdout.write("PREFLIGHT OK")
