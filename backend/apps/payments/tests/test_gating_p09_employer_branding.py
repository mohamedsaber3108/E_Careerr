"""P09: employer branding gate. Inert while entitlements_enforced is OFF."""
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.employers.models import EmployerProfile, EmployerTeamMember
from apps.jobs.models import Company
from apps.payments.models import PlanFeature
from apps.payments.tests.gating_support import refused, seed_catalogue, switch

pytestmark = pytest.mark.django_db

URL = "/api/v1/employer/profile/company/"


@pytest.fixture
def client(django_user_model):
    seed_catalogue()  # employer-free: employer_branding = basic
    company = Company.objects.create(name="Gate Corp", slug="gate-corp", industry="technology",
                                     website="https://gatecorp.example.com", is_active=True)
    user = django_user_model.objects.create_user(email="owner@gatecorp.example.com", password="Pass1234!",
                                                 role="employer")
    EmployerProfile.objects.create(user=user, company=company, job_title="CEO", is_verified=True)
    EmployerTeamMember.objects.create(user=user, company=company, role="owner", is_active=True,
                                      accepted_at=timezone.now())
    api = APIClient()
    api.force_authenticate(user=user)
    return api


def test_off_by_default_changes_nothing(client):
    PlanFeature.objects.filter(feature__key="employer_branding").delete()
    assert not refused(client.get(URL))


def test_on_plan_without_the_feature_is_refused(client):
    switch(True)
    PlanFeature.objects.filter(feature__key="employer_branding").delete()
    r = client.get(URL)
    assert r.status_code == 402
    assert r.json()["errors"]["feature"] == "employer_branding"


def test_on_plan_with_the_feature_passes(client):
    switch(True)
    assert not refused(client.get(URL))
