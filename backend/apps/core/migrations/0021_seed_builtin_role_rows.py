"""Seed one editable row per built-in role bundle (spec 01 6.3). Idempotent.

Each row starts equal to rbac.ROLE_BUNDLES. super_admin and admin are not seeded: Super Admin must always hold
the whole catalogue, and the implicit admin level is the fallback every other bundle is checked against.
Until a row is edited, nothing changes for anybody; with no row, rbac falls back to the code constant.
"""
from django.db import migrations

SKIP = ("super_admin", "admin")


def seed(apps, schema_editor):
    from apps.core import rbac

    CustomRole = apps.get_model("core", "CustomRole")
    for key, (_level, label, perms) in rbac.ROLE_BUNDLES.items():
        if key in SKIP or CustomRole.objects.filter(builtin_key=key).exists():
            continue
        name = f"{label} (built-in)"
        CustomRole.objects.get_or_create(
            name=name,
            defaults={"description": f"Editable copy of the built-in {label} role.", "permissions": list(perms),
                      "is_template": True, "builtin_key": key},
        )


class Migration(migrations.Migration):
    dependencies = [("core", "0020_roles2_scopes_limits")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
