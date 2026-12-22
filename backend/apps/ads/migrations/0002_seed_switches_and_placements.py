"""FT-17: seed the master switch `ads` (OFF), one placement per allowed place (all OFF), and the catalogue feature
`ad_free` (a plan perk: plans that have it never see ads).

Data step only, get_or_create: an admin's edit is never overwritten, and no Package, Plan, PlanPrice or price is
read or written. Plan matrix cells come from the seed command (`seed_pricing_catalog`, values in
`apps/payments/catalogue_suggested.py`: Free no, Pro and Plus yes).
"""
from django.db import migrations

SURFACES = ("dashboard", "for_you", "jobs_list", "job_detail")
FEATURE = "ad_free"
FEATURE_LABEL_EN = "Ad-free experience"
FEATURE_LABEL_AR = "تجربة بدون إعلانات"


def seed(apps, schema_editor):
    FeatureFlag = apps.get_model("core", "FeatureFlag")
    # OFF: no ad is ever served until the owner turns this on in the admin (Feature flags).
    FeatureFlag.objects.get_or_create(key="ads", defaults={
        "label": "Ads (sponsored cards) / الإعلانات", "category": "platform", "is_enabled": False,
        "description": ("Master switch for sponsored cards. Off: no ad shows anywhere. On: only approved ads in "
                        "placements that are switched on. Never in a CV, an interview, Rashid's chat or the apply "
                        "flow. | المفتاح الرئيسي للإعلانات. وهو مغلق: لا يظهر أي إعلان.")})
    AdPlacement = apps.get_model("ads", "AdPlacement")
    for surface in SURFACES:
        AdPlacement.objects.get_or_create(surface=surface, defaults={"enabled": False})
    Feature = apps.get_model("payments", "Feature")
    Feature.objects.get_or_create(key=FEATURE, defaults={
        "type": "bool", "period": "none", "label_en": FEATURE_LABEL_EN, "label_ar": FEATURE_LABEL_AR,
        "audience": "individual", "enum_values": []})
    # ON (same as the code default with no row): a row gives the admin the switch; turning it off changes nothing here.
    FeatureFlag.objects.get_or_create(key=FEATURE, defaults={
        "label": FEATURE_LABEL_EN, "category": "catalogue", "is_enabled": True,
        "description": "Kill switch for this catalogue feature. Off blocks it for everyone."})


class Migration(migrations.Migration):

    dependencies = [
        ("ads", "0001_initial"),
        ("payments", "0020_daily_plan_feature"),
        ("core", "0003_rule_featureflag_category_featureflag_employer_only_and_more"),
    ]

    operations = [
        # Reverse is a no-op: the rows may be edited by an admin or already in a plan matrix.
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
