"""The owner's pricing approval sheet is generated from the seed data, and the committed copy is kept current."""
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient
from django.contrib.auth import get_user_model

from apps.core.models import AuditEvent
from apps.payments import catalogue_suggested as s
from apps.payments.catalogue_labels import NEW_FEATURES as ALL_NEW
from apps.payments.catalogue_switches import UPGRADE_KEYS
from apps.payments.management.commands import pricing_approval_table as cmd
from apps.payments.models import Plan, PlanFeature

User = get_user_model()
NEW_FEATURES = {k: v for k, v in ALL_NEW.items() if k not in UPGRADE_KEYS}  # the sheet lists approved values only
SHEET = Path(__file__).resolve().parents[4] / "audit" / "PRICING_APPROVAL.md"


def _run(*args):
    out = StringIO()
    call_command("pricing_approval_table", *args, stdout=out)
    return out.getvalue()


def test_the_table_lists_all_19_features_across_7_plans_with_the_seeded_values():
    text = cmd.build()
    assert _run().strip() == text.strip()
    section = text.split("## 1.")[1].split("## 2.")[0]
    rows = [r for r in section.splitlines() if r.startswith("| ") and "`" in r]
    assert len(rows) == len(NEW_FEATURES) == 19  # the 11 of spec 07, the 2 Rashid features of spec 11, trust and daily plan of spec 14, company insight and upgrade moments (E4, E11), ad_free (FT-17), monthly report (FT-18)
    for (key, (_t, _p, label, _ar)), row in zip(NEW_FEATURES.items(), rows):
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert len(cells) == 8 and f"`{key}`" in cells[0]
        assert cells[1:] == [cmd.cell(s.SUGGESTED[key].get(p)) for p in s.ALL_PLANS]
    assert "| Career goals and learning plan (`career_goals`, limit) | 1 | 5 | unlimited | not assigned" in section


def test_prices_come_from_the_catalogue_with_vat_inclusive_and_rounding():
    text = cmd.build()
    section = text.split("## 3.")[1].split("## 4.")[0]
    assert "14% VAT, shown inclusive" in section
    assert "| Pro (individual) | month | 99.00 | 86.84 | 12.16 |" in section  # 9900 / 1.14 = 86.84
    assert "| Starter (employer) | month | 499.00 | 437.72 | 61.28 |" in section
    assert "| Scale (employer) | year | 47,990.00 |" in section
    assert "| Free (individual) | - | free |" in section
    for gross, net, vat in ((9900, 8684, 1216), (49900, 43772, 6128)):
        assert net + vat == gross
    assert "`addon-featured-boost`" in section and "`sprint` (bundle)" in section


def test_planned_features_are_marked_and_the_change_list_is_there():
    text = cmd.build()
    planned = text.split("## 2.")[1].split("## 3.")[0]
    assert "`featured_jobs`" in planned and "`priority_support`" in planned and "Planned" in planned
    assert "entitlements_enforced" in text.split("## 4.")[1] and "Today." in text


def test_the_committed_sheet_equals_the_generated_one():
    assert SHEET.is_file(), "run: python manage.py pricing_approval_table --out audit/PRICING_APPROVAL.md"
    assert SHEET.read_text(encoding="utf-8") == cmd.build()


def test_out_writes_the_file(tmp_path):
    target = tmp_path / "sheet.md"
    call_command("pricing_approval_table", "--out", str(target), stdout=StringIO())
    assert target.read_text(encoding="utf-8") == cmd.build()


@pytest.mark.django_db
def test_the_owner_can_approve_the_suggested_values_of_a_plan_without_changing_them():
    call_command("seed_pricing_catalog", verbosity=0)
    admin = User.objects.create_user(email="ap-admin@example.test", password=None, role="admin")
    c = APIClient()
    c.force_authenticate(admin)
    plan = Plan.objects.get(slug="individual-pro")
    url = f"/api/v1/payments/admin/pricing/plans/{plan.uuid}/approve-suggested/"
    assert c.post(url, {}, format="json").status_code == 400  # reason
    before = {pf.feature.key: pf.value_json for pf in plan.plan_features.all()}
    r = c.post(url, {"reason": "owner approved 2026-12"}, format="json")
    assert r.status_code == 200 and r.json()["data"]["approved"] == sum("individual-pro" in v for v in s.SUGGESTED.values())
    assert not PlanFeature.objects.filter(plan=plan, source=s.SUGGESTED_SOURCE).exists()
    assert {pf.feature.key: pf.value_json for pf in plan.plan_features.all()} == before
    assert AuditEvent.objects.filter(action="pricing.matrix.approve_suggested", result="allowed").exists()
    assert PlanFeature.objects.filter(plan__slug="individual-plus", source=s.SUGGESTED_SOURCE).exists()  # other plans untouched
    assert c.post(url, {"reason": "again"}, format="json").status_code == 409
    nobody = APIClient()
    nobody.force_authenticate(User.objects.create_user(email="ap-no@example.test", password=None, role="jobseeker"))
    assert nobody.post(url, {"reason": "x"}, format="json").status_code in (401, 403)
