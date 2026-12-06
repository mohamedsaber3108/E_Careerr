"""Spec 04 task 1: company verification queue and company state changes."""
import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import AuditEvent
from apps.employers.models import EmployerProfile
from apps.jobs.models import Company

User = get_user_model()
BASE = "/api/v1/admin-api"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


def _admin(email="adm-c@example.test"):
    u = User.objects.create_user(email=email, password=None, role="admin")
    c = APIClient()
    c.force_authenticate(u)
    return c


def _employer(n=1, requested=True, domain="acme.test"):
    company = Company.objects.create(name=f"Acme {n}", slug=f"acme-{n}", domain=domain)
    user = User.objects.create_user(email=f"hr{n}@acme.test", password=None, role="employer")
    return EmployerProfile.objects.create(
        user=user, company=company, job_title="HR",
        verification_requested_at=timezone.now() if requested else None, verification_note="please")


@pytest.mark.django_db
def test_queue_lists_pending_with_domain_check_and_needs_permission():
    p = _employer()
    _employer(2, requested=False)
    rows = _admin().get(f"{BASE}/company-verifications/").json()["data"]["results"]
    assert [r["id"] for r in rows] == [p.pk]
    assert rows[0]["domain_email_match"] is True and rows[0]["state"] == "pending"
    cand = User.objects.create_user(email="cand-c@example.test", password=None, role="jobseeker")
    c = APIClient()
    c.force_authenticate(cand)
    assert c.get(f"{BASE}/company-verifications/").status_code == 403
    assert _admin("a2@example.test").get(f"{BASE}/company-verifications/?state=bogus").status_code == 400


@pytest.mark.django_db
def test_approve_reject_revoke_are_audited_and_need_a_reason():
    p = _employer()
    c = _admin()
    url = f"{BASE}/company-verifications/{p.pk}/decision/"
    assert c.post(url, {"decision": "approve"}, format="json").status_code == 400
    assert c.post(url, {"decision": "nope", "reason": "x"}, format="json").status_code == 400
    assert c.post(url, {"decision": "reject", "reason": "no documents"}, format="json").status_code == 200
    p.refresh_from_db()
    assert not p.is_verified and p.verification_rejected_at and p.verification_decision_note == "no documents"
    assert c.get(f"{BASE}/company-verifications/?state=rejected").json()["data"]["results"][0]["id"] == p.pk
    assert c.post(url, {"decision": "approve", "reason": "docs ok"}, format="json").status_code == 200
    p.refresh_from_db()
    assert p.is_verified and p.verified_by is not None and p.verification_rejected_at is None
    assert c.post(url, {"decision": "approve", "reason": "again"}, format="json").status_code == 409
    assert c.post(url, {"decision": "revoke", "reason": "fraud"}, format="json").status_code == 200
    p.refresh_from_db()
    assert not p.is_verified
    actions = set(AuditEvent.objects.filter(result="allowed").values_list("action", flat=True))
    assert {"employers.verification.reject", "employers.verification.approve",
            "employers.verification.revoke"} <= actions
    assert c.post(f"{BASE}/company-verifications/999999/decision/",
                  {"decision": "approve", "reason": "x"}, format="json").status_code == 404


@pytest.mark.django_db
def test_company_suspend_and_reactivate_audited():
    p = _employer()
    c = _admin()
    url = f"{BASE}/companies/{p.company.uuid}/suspend/"
    assert c.post(url, {}, format="json").status_code == 400
    assert c.post(url, {"reason": "scam"}, format="json").status_code == 200
    p.company.refresh_from_db()
    assert p.company.is_active is False
    assert c.post(f"{BASE}/companies/{p.company.uuid}/reactivate/", {"reason": "cleared"}, format="json").status_code == 200
    p.company.refresh_from_db()
    assert p.company.is_active is True
    assert AuditEvent.objects.filter(action="companies.suspend", result="allowed").exists()
    assert AuditEvent.objects.filter(action="companies.reactivate", result="allowed").exists()
