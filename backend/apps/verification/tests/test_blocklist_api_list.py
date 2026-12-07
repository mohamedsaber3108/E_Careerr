"""Blocklist API for the console: category filter, search, paging, who changed it and when."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.admin_api_blocklist import split_reason
from apps.verification import models as vm
from apps.verification.models import BlockedDomain

User = get_user_model()
pytestmark = pytest.mark.django_db
BASE = "/api/v1/admin-api/blocklist/domains/"


@pytest.fixture(autouse=True)
def _fresh():
    vm.clear_blocked_cache()


@pytest.fixture
def admin():
    return User.objects.create_user(email="adm-bl2@example.test", password=None, role="admin")


def _c(u):
    c = APIClient()
    c.force_authenticate(u)
    return c


def test_split_reason_understands_new_and_old_rows():
    assert split_reason("Job aggregator: Jora (Seek group)") == ("Job aggregator", "Jora (Seek group)")
    assert split_reason("Regional aggregator") == ("Regional aggregator", "")
    assert split_reason("Job aggregator (Master Resource Directive §E/§S)")[0] == "Job aggregator"
    assert split_reason("Social media")[0] == "Social media"
    assert split_reason("Wellfound internal apply is not a verified destination")[0] == "Other"


def test_category_filter_is_server_side_and_other_catches_the_rest(admin):
    c = _c(admin)
    reg = c.get(BASE + "?category=Regional aggregator&page_size=100").json()["data"]
    assert reg["count"] > 0 and all(r["category"] == "Regional aggregator" for r in reg["results"])
    other = c.get(BASE + "?category=Other&page_size=100").json()["data"]["results"]
    assert other and all(r["category"] == "Other" for r in other)
    assert "wellfound.com" in {r["domain"] for r in other}
    assert "Regional aggregator" in c.get(BASE).json()["data"]["categories"]


def test_paging_search_and_active_filter(admin):
    c = _c(admin)
    p1 = c.get(BASE + "?page_size=5").json()["data"]
    p2 = c.get(BASE + "?page_size=5&page=2").json()["data"]
    assert len(p1["results"]) == 5 and p1["count"] == p2["count"] > 10
    assert not ({r["domain"] for r in p1["results"]} & {r["domain"] for r in p2["results"]})
    assert [r["domain"] for r in c.get(BASE + "?q=jobzella").json()["data"]["results"]] == ["jobzella.com"]
    BlockedDomain.objects.filter(domain="jobzella.com").update(is_active=False)
    assert c.get(BASE + "?q=jobzella&active=1").json()["data"]["count"] == 0
    assert c.get(BASE + "?q=jobzella&active=0").json()["data"]["count"] == 1


def test_add_with_category_note_and_reason_then_who_changed_it(admin):
    c = _c(admin)
    r = c.post(BASE, {"domain": "newagg.example.eg", "category": "Regional aggregator", "note": "Reposts Egyptian jobs",
                      "reason": "seen redirecting applicants"}, format="json")
    assert r.status_code == 201
    row = r.json()["data"]
    assert row["category"] == "Regional aggregator" and row["note"] == "Reposts Egyptian jobs"
    assert row["last_action"] == "add" and row["last_by"] == "adm-bl2@example.test" and row["last_reason"] == "seen redirecting applicants"
    assert BlockedDomain.objects.get(domain="newagg.example.eg").reason == "Regional aggregator: Reposts Egyptian jobs"
    bad = c.post(BASE, {"domain": "x1.example.eg", "category": "Nonsense", "reason": "r"}, format="json")
    assert bad.status_code == 400 and bad.json()["errors"]["code"] == "bad_category"
    c.post(BASE + f"{BlockedDomain.objects.get(domain='newagg.example.eg').uuid}/deactivate/", {"reason": "false alarm"}, format="json")
    listed = c.get(BASE + "?q=newagg").json()["data"]["results"][0]
    assert listed["is_active"] is False and listed["last_action"] == "deactivate" and listed["last_reason"] == "false alarm"
    assert listed["last_at"]


def test_the_ats_refusal_message_names_the_host(admin):
    r = _c(admin).post(BASE, {"domain": "greenhouse.io", "reason": "x"}, format="json")
    assert r.status_code == 409 and "greenhouse.io" in r.json()["message"] and r.json()["errors"]["code"] == "ats_conflict"
