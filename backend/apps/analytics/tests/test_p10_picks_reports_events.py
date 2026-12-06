"""P10: daily picks, XLSX report delivery, event coverage (spec 08 tasks 2, 3, 4)."""
import datetime
import io
from pathlib import Path
from unittest import mock

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.analytics import daily_picks, event_coverage, reports, signals, taxonomy
from apps.analytics.models import DailyPick, SavedReport
from apps.career.models import CareerProfile
from apps.core.models import AdminRoleAssignment, FeatureFlag
from apps.jobs.models import Company, Job, Tag
from apps.users.models import SavedJob

User = get_user_model()
pytestmark = pytest.mark.django_db
URL = "/api/v1/analytics/daily-picks/"
ENTITLED = "apps.analytics.daily_picks.entitled"


def _flag(on=True):
    FeatureFlag.objects.update_or_create(key="daily_picks", defaults={"label": "d", "is_enabled": on})
    cache.clear()


def _job(slug, skills):
    company = Company.objects.create(name=f"Co {slug}", slug=f"co-{slug}")
    job = Job.objects.create(
        company=company, title=f"Role {slug}", slug=slug, location="Remote", location_type="remote",
        industry="technology", experience_level="mid", description="d", source_url="https://b.example/" + slug,
        direct_apply_url="https://a.example/" + slug, apply_url_verified=True, posted_at=datetime.date.today(),
        quality_state="direct_verified")
    for name in skills:
        tag, _ = Tag.objects.get_or_create(name=name, defaults={"slug": name})
        job.tags.add(tag)
    return job


@pytest.fixture
def user():
    u = User.objects.create_user(email="dp@example.test", password="pw-12345-Ok")
    CareerProfile.objects.create(user=u, skills=["python", "django"], experience_years=4, open_to_remote=True)
    return u


def test_route_off_by_default(user):
    c = APIClient()
    c.force_authenticate(user)
    assert c.get(URL).status_code == 403


def test_not_entitled_gets_flag_and_no_picks(user):
    _flag()
    _job("a", ["python"])
    c = APIClient()
    c.force_authenticate(user)
    with mock.patch(ENTITLED, return_value=False):
        d = c.get(URL).json()["data"]
    assert d == {"entitled": False, "picks": []}
    assert DailyPick.objects.count() == 0


def test_entitled_user_gets_explained_picks_once_per_day(user):
    _flag()
    _job("a", ["python", "django"])
    _job("b", ["python"])
    c = APIClient()
    c.force_authenticate(user)
    with mock.patch(ENTITLED, return_value=True):
        first = c.get(URL).json()["data"]
        again = c.get(URL).json()["data"]
    assert first["entitled"] is True and len(first["picks"]) == 2
    assert all(p["reasons"] and p["score"] >= daily_picks.MIN_SCORE for p in first["picks"])
    assert [p["job_id"] for p in first["picks"]] == [p["job_id"] for p in again["picks"]]
    assert DailyPick.objects.count() == 2


def test_saved_jobs_and_recent_picks_are_not_repeated(user):
    _flag()
    a, b = _job("a", ["python", "django"]), _job("b", ["python"])
    SavedJob.objects.create(user=user, job=a)
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    with mock.patch(ENTITLED, return_value=True):
        DailyPick.objects.create(user=user, day=yesterday, job=b, score=50, reasons=["x"])
        assert daily_picks.build_for_user(user) == []


def test_run_daily_is_noop_when_switch_off_and_builds_when_on(user):
    _job("a", ["python", "django"])
    _flag(False)
    assert daily_picks.run_daily() == 0
    _flag(True)
    with mock.patch(ENTITLED, return_value=True):
        assert daily_picks.run_daily() == 1


# ── reports: CSV and XLSX ───────────────────────────────────────────────

def _analyst(email="an@example.test"):
    u = User.objects.create_user(email=email, password=None, role="jobseeker")
    AdminRoleAssignment.objects.create(user=u, role="analyst")
    return u


@pytest.mark.parametrize("formats,names", [
    ("csv", ["1-report.csv"]), ("xlsx", ["1-report.xlsx"]), ("both", ["1-report.csv", "1-report.xlsx"])])
def test_report_attachments_follow_the_chosen_format(formats, names):
    u = _analyst()
    rep = SavedReport.objects.create(pk=1, name="R", dashboards=["candidate"], schedule="weekly",
                                     recipients=[u.pk], formats=formats)
    mail.outbox.clear()
    assert reports.deliver(rep) == 1
    assert [a[0] for a in mail.outbox[0].attachments] == names


def test_xlsx_content_matches_csv_rows_and_neutralises_formulas():
    from openpyxl import load_workbook

    rep = SavedReport.objects.create(name="=SUM(A1)", dashboards=["candidate"])
    wb = load_workbook(io.BytesIO(reports.render_xlsx(rep)))
    rows = [[c for c in r] for r in wb.active.iter_rows(values_only=True)]
    assert rows[0][:2] == ["report", "'=SUM(A1)"]
    assert any(r[0] == "candidate" for r in rows)
    assert reports.render_csv(rep).count("\n") >= len([r for r in rows if r and r[0]])


def test_report_format_validated_on_the_admin_api():
    admin = User.objects.create_user(email="rf@example.test", password=None, role="admin")
    FeatureFlag.objects.update_or_create(key="analytics_console", defaults={"label": "x", "is_enabled": True})
    cache.clear()
    c = APIClient()
    c.force_authenticate(admin)
    body = {"name": "F", "dashboards": ["candidate"], "formats": "pdf"}
    assert c.post("/api/v1/admin-api/analytics/reports/", body, format="json").status_code == 400
    ok = c.post("/api/v1/admin-api/analytics/reports/", {**body, "formats": "both"}, format="json")
    assert ok.status_code == 201 and ok.json()["data"]["formats"] == "both"


# ── events ──────────────────────────────────────────────────────────────

def test_upgrade_viewed_is_a_client_event_with_no_free_text():
    spec, props = taxonomy.validate_event("upgrade_viewed", {"feature": "cv_tailor", "reason": "limit_reached"})
    assert spec.purpose == taxonomy.ANALYTICS and props["feature"] == "cv_tailor"
    with pytest.raises(taxonomy.TaxonomyError):
        taxonomy.validate_event("upgrade_viewed", {"feature": "x", "email": "a@b.c"})


def test_every_required_event_is_emitted_from_its_place_and_no_gap_remains():
    root = Path(__file__).resolve().parents[4]
    if not (root / "frontend" / "src").exists():
        pytest.skip("frontend sources not in this checkout")
    missing = set()
    for name, event_type, origin, where, marker in event_coverage.COVERAGE:
        if where is None:
            missing.add(name)
            assert marker  # a gap must say why
            continue
        assert marker in (root / where).read_text(encoding="utf-8"), f"{name}: {marker} not in {where}"
        if origin == "client":
            assert event_type in taxonomy.EVENTS, f"{name}: {event_type} not in the taxonomy"
    assert missing == event_coverage.KNOWN_GAPS
    assert len(event_coverage.COVERAGE) == 12


def test_order_events_fire_once_each_and_carry_no_payment_data():
    from apps.payments.models import Order, Package

    u = User.objects.create_user(email="o@example.test", password=None)
    pkg = Package.objects.create(name="Pro", slug="pro-m", audience="individual", price_amount=9900,
                                 interval="month")
    with mock.patch("apps.events.emitter.emit") as emit:
        order = Order.objects.create(user=u, package=pkg, subtotal=100, total=100)
        order.status = "paid"
        order.save(update_fields=["status"])
        order.save(update_fields=["status"])  # already paid: no second event
    names = [c.kwargs["event_type"] for c in emit.call_args_list]
    assert names == [signals.CHECKOUT_STARTED, signals.PAYMENT_SUCCEEDED]
    assert all(set(c.kwargs["data"]) == {"platform"} for c in emit.call_args_list)


def test_dismiss_stores_feedback_emits_event_and_validates(user):
    from apps.users.models import RecommendationFeedback

    job = _job("d1", ["python"])
    c = APIClient()
    assert c.post("/api/v1/analytics/recommendation-dismiss/", {"job_id": str(job.pk)}, format="json").status_code in (401, 403)
    c.force_authenticate(user)
    assert c.post("/api/v1/analytics/recommendation-dismiss/", {"job_id": "nope"}, format="json").status_code == 404
    with mock.patch("apps.analytics.views_dismiss.emit") as emit:
        r = c.post("/api/v1/analytics/recommendation-dismiss/", {"job_id": str(job.pk)}, format="json")
    assert r.status_code == 200
    assert RecommendationFeedback.objects.filter(user=user, job=job, signal="dismiss").count() == 1
    assert emit.call_args.kwargs["event_type"] == "job_dismissed"


def test_dismiss_switch_off_refuses(user):
    FeatureFlag.objects.update_or_create(key="recommendation_dismiss", defaults={"label": "d", "is_enabled": False})
    cache.clear()
    c = APIClient()
    c.force_authenticate(user)
    assert c.post("/api/v1/analytics/recommendation-dismiss/", {"job_id": "x"}, format="json").status_code == 403
