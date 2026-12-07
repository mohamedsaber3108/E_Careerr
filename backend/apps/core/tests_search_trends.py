"""P01: search trends (normalised, aggregate, threshold of 3, no user data, audited export, AI draft summary)."""
import csv
import io
import json
from datetime import timedelta
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core import search_trends as st
from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.events.models import EventLog

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/admin-api/search-trends/"


@pytest.fixture
def on():
    FeatureFlag.objects.update_or_create(key="search_trends", defaults={"label": "x", "is_enabled": True})


def _boss():
    u = User.objects.create_user(email="trend-boss@example.test", password=None, is_superuser=True)
    c = APIClient()
    c.force_authenticate(u)
    return u, c


def _search(query, n=1, results=5, location="", days_ago=1, user=None):
    for _ in range(n):
        e = EventLog.objects.create(
            event_type="search_performed", category="search", user=user, ip_address="10.1.2.3",
            session_id="sess-secret", data={"query": query, "filters": {"location": location} if location else {},
                                            "results_count": results})
        EventLog.objects.filter(pk=e.pk).update(created_at=timezone.now() - timedelta(days=days_ago))


# ── normalisation ─────────────────────────────────────────────────────────

def test_normalise_folds_case_space_and_arabic_variants():
    assert st.normalise("  Python   Developer ") == "python developer"
    assert st.normalise("أُستاذ") == st.normalise("استاذ")           # tashkeel and hamza on alef
    assert st.normalise("مهنـــدس") == "مهندس"                         # tatweel
    assert st.normalise("مبرمج جافا ٣") == "مبرمج جافا 3"              # Arabic-Indic digits
    assert st.normalise("على") == st.normalise("علي")                  # alef maqsura and yaa


def test_language_and_region_detection():
    assert st.language_of("مهندس") == "ar" and st.language_of("engineer") == "en"
    assert st.region_of("engineer", "Cairo") == "egypt"
    assert st.region_of("مبرمج في الرياض", "") == "gulf"
    assert st.region_of("engineer", "London") == "other"
    assert st.region_of("engineer", "") == "unknown"
    assert st.region_of("woman engineer", "") == "unknown"  # "oman" inside another word is not Oman


# ── the numbers ───────────────────────────────────────────────────────────

def test_queries_below_the_threshold_are_dropped_and_variants_are_merged(on):
    _boss_user, c = _boss()
    _search("Python Developer", 2)
    _search("python  developer", 1)       # three searches once normalised
    _search("rare thing", 2)              # only two: never shown
    d = c.get(URL).json()["data"]
    assert [(r["query"], r["count"]) for r in d["top"]] == [("python developer", 3)]
    assert d["min_count"] == 3 and "rare thing" not in json.dumps(d)


def test_personal_looking_queries_are_never_shown_even_when_frequent(on):
    _boss_user, c = _boss()
    _search("someone@example.com", 5)
    _search("01012345678", 5)
    _search("accountant", 3)
    assert [r["query"] for r in c.get(URL).json()["data"]["top"]] == ["accountant"]


def test_the_answer_holds_no_user_ip_or_session(on):
    boss, c = _boss()
    person = User.objects.create_user(email="seeker@example.test", password=None, role="jobseeker")
    _search("nurse", 4, user=person)
    raw = c.get(URL).content.decode()
    for secret in ("seeker@example.test", "10.1.2.3", "sess-secret", str(person.pk) + '"'):
        assert secret not in raw
    assert set(c.get(URL).json()["data"]["top"][0]) == {"query", "count", "zero_results"}


def test_zero_result_queries(on):
    _boss_user, c = _boss()
    _search("underwater welder", 3, results=0)
    _search("nurse", 3, results=4)
    d = c.get(URL).json()["data"]
    assert d["zero_results"] == [{"query": "underwater welder", "count": 3}]
    assert {r["query"]: r["zero_results"] for r in d["top"]} == {"underwater welder": 3, "nurse": 0}


def test_rising_week_over_week_with_new_and_growing(on):
    _boss_user, c = _boss()
    _search("data analyst", 6, days_ago=2)
    _search("data analyst", 3, days_ago=9)     # previous week: 3 -> now 6 (+100%)
    _search("prompt engineer", 4, days_ago=1)  # not seen before: new
    _search("accountant", 3, days_ago=1)
    _search("accountant", 5, days_ago=10)      # fell: not rising
    _search("tiny", 1, days_ago=10)
    _search("designer", 3, days_ago=1)
    _search("designer", 2, days_ago=9)         # earlier count below 3 is not shown: counted as new
    rising = {r["query"]: r for r in c.get(URL).json()["data"]["rising"]}
    assert rising["data analyst"]["change_pct"] == 100 and rising["data analyst"]["previous"] == 3
    assert rising["prompt engineer"]["is_new"] is True
    assert rising["designer"]["is_new"] is True and rising["designer"]["previous"] == 0
    assert "accountant" not in rising


def test_filters_by_region_and_language_and_period(on):
    _boss_user, c = _boss()
    _search("engineer", 3, location="Cairo")
    _search("engineer", 3, location="Riyadh")
    _search("مهندس", 3)
    assert {r["query"] for r in c.get(URL + "?region=egypt").json()["data"]["top"]} == {"engineer"}
    gulf = c.get(URL + "?region=gulf").json()["data"]["top"]
    assert [(r["query"], r["count"]) for r in gulf] == [("engineer", 3)]
    assert [r["query"] for r in c.get(URL + "?language=ar").json()["data"]["top"]] == ["مهندس"]
    _search("old search", 3, days_ago=20)
    assert "old search" not in json.dumps(c.get(URL + "?days=7").json())
    assert "old search" in json.dumps(c.get(URL + "?days=30").json())


@pytest.mark.parametrize("q", ["days=5", "days=x", "region=mars", "language=fr"])
def test_bad_filters_are_400(on, q):
    _boss_user, c = _boss()
    assert c.get(URL + "?" + q).status_code == 400


def test_switch_off_and_permission(on):
    FeatureFlag.objects.filter(key="search_trends").update(is_enabled=False)
    _boss_user, c = _boss()
    assert c.get(URL).status_code == 403
    FeatureFlag.objects.filter(key="search_trends").update(is_enabled=True)
    sup = User.objects.create_user(email="trend-sup@example.test", password=None)
    AdminRoleAssignment.objects.create(user=sup, role="support_agent")
    sc = APIClient()
    sc.force_authenticate(sup)
    assert sc.get(URL).status_code == 403
    cand = User.objects.create_user(email="trend-c@example.test", password=None, role="jobseeker")
    sc.force_authenticate(cand)
    assert sc.get(URL).status_code == 403


# ── export ────────────────────────────────────────────────────────────────

def test_export_is_csv_formula_safe_and_audited(on):
    boss, c = _boss()
    _search("=cmd|' /C calc'!A0 clerk", 3)
    _search("nurse", 4, results=0)
    r = c.get(URL + "export/?days=7")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.content.decode())))
    assert rows[0] == ["query", "searches", "zero_result_searches", "change_vs_previous_period"]
    assert any(x[0] == "nurse" and x[1] == "4" and x[2] == "4" for x in rows)
    assert any(x[0].startswith("'=") for x in rows)
    ev = AuditEvent.objects.get(action="search_trends.export")
    assert ev.actor_email == boss.email and ev.after["rows"] >= 2 and ev.result == "allowed"


def test_export_is_refused_when_it_cannot_be_audited(on, monkeypatch):
    from apps.core import admin_api_search_trends as mod
    from apps.core.audit import AuditWriteFailed

    def boom(**kwargs):
        raise AuditWriteFailed

    monkeypatch.setattr(mod, "record_strict", boom)
    _boss_user, c = _boss()
    _search("nurse", 3)
    r = c.get(URL + "export/")
    assert r.status_code == 503 and b"nurse" not in r.content


# ── AI summary ────────────────────────────────────────────────────────────

SUMMARY = URL + "summary/"


def _reply(text="- Nurses are rising"):
    from apps.intelligence.llm_plugin import LLMResponse

    return LLMResponse(content=text, model="m-1")


def test_summary_is_an_unsaved_ai_draft_built_only_from_counts(on):
    boss, c = _boss()
    person = User.objects.create_user(email="seeker2@example.test", password=None, role="jobseeker")
    _search("nurse", 4, user=person)
    with mock.patch("apps.intelligence.gateway.generate", return_value=_reply()) as gen:
        r = c.post(SUMMARY, {"days": 7, "answer_language": "ar"}, format="json")
    assert r.status_code == 200
    assert r.json()["data"] == {"ai_draft": True, "text": "- Nurses are rising", "model": "m-1"}
    sent = gen.call_args[0][0]
    assert "nurse" in sent.prompt and "Answer in Arabic" in sent.prompt
    for secret in ("seeker2@example.test", "10.1.2.3", "sess-secret"):
        assert secret not in sent.prompt
    assert gen.call_args.kwargs["feature"] == "search_trends_summary"
    assert AuditEvent.objects.filter(action="search_trends.summarise", actor_email=boss.email).count() == 1


def test_summary_needs_data_ai_and_permission(on):
    boss, c = _boss()
    assert c.post(SUMMARY, {}, format="json").status_code == 409  # nothing searched yet
    _search("nurse", 3)
    from apps.intelligence import gateway

    with mock.patch("apps.intelligence.gateway.generate", side_effect=gateway.AIGatewayError("down")):
        r = c.post(SUMMARY, {}, format="json")
    assert r.status_code == 503 and r.json()["errors"]["code"] == "ai_unavailable"
    analyst = User.objects.create_user(email="trend-an@example.test", password=None)
    AdminRoleAssignment.objects.create(user=analyst, role="analyst")
    ac = APIClient()
    ac.force_authenticate(analyst)
    assert ac.get(URL).status_code == 200  # may read the numbers
    assert ac.post(SUMMARY, {}, format="json").status_code == 403  # but not use the AI operator
