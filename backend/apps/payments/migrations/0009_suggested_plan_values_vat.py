"""P02: suggested plan values for the 11 new features, the VAT display setting, and the urgent_badge feature.

PlanFeature.source marks a cell as 'suggested_pending_owner_approval' until an admin edits it ('admin').
Data step: never overwrites a cell an admin changed, creates no price, does not switch enforcement on.
On a fresh database no Plan exists yet; `seed_pricing_catalog` applies the same suggestions after it creates them.
"""
from django.db import migrations, models


def forward(apps, schema_editor):
    from apps.payments import catalogue_suggested as s

    Feature = apps.get_model("payments", "Feature")
    Plan = apps.get_model("payments", "Plan")
    PlanFeature = apps.get_model("payments", "PlanFeature")
    PricingSetting = apps.get_model("payments", "PricingSetting")

    for key, (ftype, period) in s.FEATURE_FIXES.items():
        # only while no cell holds a value of the old type that an admin set
        f = Feature.objects.filter(key=key).first()
        if f is not None and f.type != ftype and not PlanFeature.objects.filter(feature=f).exclude(source="").exists():
            f.type, f.period = ftype, period
            f.save(update_fields=["type", "period"])
    Feature.objects.filter(key__in=s.FEATURE_AUDIENCE_BOTH).update(audience="both")
    u = s.URGENT_BADGE
    Feature.objects.get_or_create(key=u["key"], defaults={k: v for k, v in u.items() if k != "key"})

    row, _ = PricingSetting.objects.get_or_create(key="vat", defaults={"value_json": dict(s.VAT_DEFAULT)})
    value = dict(row.value_json or {})
    changed = False
    for k, v in s.VAT_DEFAULT.items():  # add missing keys only
        if k not in value:
            value[k], changed = v, True
    if changed:
        row.value_json = value
        row.save()

    s.apply_suggested(Plan, Feature, PlanFeature)


class Migration(migrations.Migration):

    dependencies = [
        ("payments", "0008_catalogue_completion"),
    ]

    operations = [
        migrations.AddField(
            model_name="planfeature",
            name="source",
            field=models.CharField(blank=True, default="", max_length=40,
                                   help_text="suggested_pending_owner_approval until an admin edits the cell, then admin"),
        ),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
