"""
Dry run: how many private uploads still sit under the public media folder, and where they would move.
Read-only. It never copies, moves or deletes anything; moving old files needs the owner's approval and a backup
(see audit/PRIVATE_MEDIA.md).
"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.core.storage import is_private_name

# (label, "app_label.Model", field name)
TARGETS = [
    ("cv (career profile)", "career.CareerProfile", "cv_file"),
    ("cv (user profile)", "users.UserProfile", "cv_file"),
    ("cv snapshot (application)", "employers.JobApplication", "cv_snapshot"),
    ("claim document", "jobs.CompanyClaim", "document"),
]


def plan_rows():
    """Yield (label, name, public_path, private_path, size) for each file still under the public path."""
    from django.apps import apps

    media = os.path.realpath(str(settings.MEDIA_ROOT))
    private = os.path.realpath(str(settings.PRIVATE_MEDIA_ROOT))
    for label, model_path, field in TARGETS:
        model = apps.get_model(model_path)
        names = model.objects.exclude(**{field: ""}).exclude(**{f"{field}__isnull": True}).values_list(field, flat=True)
        for name in names:
            name = str(name)
            if not is_private_name(name):
                continue
            public_path = os.path.join(media, name)
            private_path = os.path.join(private, name)
            if os.path.exists(private_path) or not os.path.exists(public_path):
                continue
            yield label, name, public_path, private_path, os.path.getsize(public_path)


class Command(BaseCommand):
    help = "Dry run: count private uploads still under the public media folder and print the planned moves."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=20, help="How many planned moves to print per type.")

    def handle(self, *args, **options):
        limit = options["limit"]
        self.stdout.write(f"MEDIA_ROOT (public):          {settings.MEDIA_ROOT}")
        self.stdout.write(f"PRIVATE_MEDIA_ROOT (private): {settings.PRIVATE_MEDIA_ROOT}")
        counts: dict[str, list] = {label: [0, 0] for label, _m, _f in TARGETS}
        printed: dict[str, int] = {}
        for label, name, public_path, private_path, size in plan_rows():
            counts[label][0] += 1
            counts[label][1] += size
            if printed.get(label, 0) < limit:
                printed[label] = printed.get(label, 0) + 1
                self.stdout.write(f"  [{label}] would move {public_path} -> {private_path}")
        self.stdout.write("")
        self.stdout.write("Files still under the public media path:")
        total = 0
        for label, (count, size) in counts.items():
            total += count
            self.stdout.write(f"  {label}: {count} files, {size} bytes")
        self.stdout.write("  student evidence: no upload field exists yet (0 files)")
        self.stdout.write(f"Total to move: {total}. DRY RUN ONLY: nothing was changed.")
