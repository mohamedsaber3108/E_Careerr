"""Remove personal data that older code wrote into EventLog.data (spec 08 R2.1, audit/EVENT_COVERAGE.md).

    python manage.py scrub_event_pii                                   dry run (the default): counts only
    python manage.py scrub_event_pii --apply --limit 5000 --confirm-backup

Dry run reads, prints how many rows per event type hold identifying keys and which key names (never a value),
and changes nothing. With --apply it changes at most --limit rows per run, in batches, and writes one audit
row. The change: drop the identifying keys (the list is `PII_KEYS` in apps/events/emitter.py, nested too); a
Rashid message (`ai_message_sent`) is replaced by `chars`, its length. Running again continues where the
last run stopped, and a scrubbed row is never changed twice.

A live run is an owner step: take a database backup first and say so with --confirm-backup.
"""
import re
from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.models import TextField
from django.db.models.functions import Cast

from apps.events.emitter import PII_KEYS, pii_keys_for, scrub_event_data
from apps.events.models import EventLog


def candidates():
    qs = EventLog.objects.all()
    if connection.vendor == "postgresql":
        # Let the database skip clean rows. The JSON text is searched for a quoted key name followed by a colon,
        # so keys at any depth (nested dicts, dicts inside lists) are found; plan() makes the exact decision.
        names = "|".join(re.escape(k) for k in sorted(PII_KEYS | {"name"}))
        qs = qs.annotate(_text=Cast("data", TextField())).filter(_text__iregex=rf'"({names})"\s*:')
    return qs.order_by("pk")


def _find_keys(data, keys, found=None):
    found = set() if found is None else found
    if isinstance(data, dict):
        for k, v in data.items():
            if str(k).lower() in keys:
                found.add(str(k).lower())
            _find_keys(v, keys, found)
    elif isinstance(data, (list, tuple)):
        for v in data:
            _find_keys(v, keys, found)
    return found


def plan(row):
    """(new_data, removed_key_names) for a row that holds identifying keys, else None."""
    keys = _find_keys(row.data, pii_keys_for(row.event_type))
    if not keys:
        return None
    new = scrub_event_data(row.data, row.event_type)
    if row.event_type == "ai_message_sent" and isinstance(row.data, dict) and "message" in row.data \
            and "chars" not in new:
        new["chars"] = len(str(row.data.get("message") or ""))
    return new, keys


class Command(BaseCommand):
    help = "Dry run by default: count EventLog rows that hold personal data. --apply scrubs at most --limit rows."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="change rows (needs --limit and --confirm-backup)")
        parser.add_argument("--limit", type=int, default=0, help="most rows to change in this run")
        parser.add_argument("--batch", type=int, default=500, help="rows per transaction")
        parser.add_argument("--confirm-backup", action="store_true", help="a database backup was taken first")

    def handle(self, *args, apply=False, limit=0, batch=500, confirm_backup=False, **opts):
        if apply:
            if limit < 1:
                raise CommandError("--apply needs --limit N (N at least 1)")
            if not confirm_backup:
                raise CommandError("--apply needs --confirm-backup: take a database backup first")
            return self._apply(limit, max(1, batch))
        self._dry_run(max(1, batch))

    # ── dry run ──
    def _dry_run(self, batch):
        rows, keys = Counter(), {}
        for row in candidates().iterator(chunk_size=batch):
            found = plan(row)
            if found:
                rows[row.event_type] += 1
                keys.setdefault(row.event_type, Counter()).update(found[1])
        self.stdout.write("DRY RUN: nothing was changed.")
        if not rows:
            self.stdout.write("No EventLog row holds identifying keys.")
            return
        for event_type, n in rows.most_common():
            names = ", ".join(f"{k} x{c}" for k, c in sorted(keys[event_type].items()))
            extra = "; message text replaced by its length (chars)" if event_type == "ai_message_sent" else ""
            self.stdout.write(f"  {event_type}: {n} rows; drop keys: {names}{extra}")
        self.stdout.write(f"Total rows to change: {sum(rows.values())}")
        self.stdout.write("To apply (owner step, after a backup): --apply --limit N --confirm-backup")

    # ── apply ──
    def _apply(self, limit, batch):
        changed, by_type, last_pk = 0, Counter(), 0
        while changed < limit:
            chunk = list(candidates().filter(pk__gt=last_pk)[:min(batch, limit - changed)])
            if not chunk:
                break
            updates = []
            for row in chunk:
                last_pk = row.pk
                found = plan(row)
                if found:
                    row.data = found[0]
                    updates.append(row)
                    by_type[row.event_type] += 1
            with transaction.atomic():
                EventLog.objects.bulk_update(updates, ["data"])
            changed += len(updates)
        if not changed:  # nothing changed: no audit row
            self.stdout.write("Scrubbed 0 rows (none).")
            return
        from apps.core.audit import record

        record(action="events.scrub_pii", target="events_log", reason="management command scrub_event_pii",
               after={"rows": changed, "limit": limit, "by_type": dict(by_type)})
        self.stdout.write(f"Scrubbed {changed} rows ({', '.join(f'{k}: {v}' for k, v in by_type.items()) or 'none'}).")
