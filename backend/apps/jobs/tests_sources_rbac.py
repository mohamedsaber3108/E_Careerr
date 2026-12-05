"""O19-11.4: sources need sources.manage; the public list hides scraper health; writes are audited."""
import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AdminRoleAssignment, AuditEvent
from apps.jobs.models import Source

User = get_user_model()
pytestmark = pytest.mark.django_db

LIST = "/api/v1/jobs/sources/"
HEALTH_FIELDS = {"error_count", "rate_limit_override", "last_run_status", "consecutive_zero_yield_runs", "adaptive_allowed"}


def _client(user=None):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


@pytest.fixture
def sources():
    live = Source.objects.create(name="Live Board", slug="live-board", url="https://live.example.com", is_active=True)
    paused = Source.objects.create(name="Paused Board", slug="paused-board", url="https://paused.example.com", is_active=False)
    return live, paused


@pytest.fixture
def manager():
    u = User.objects.create_user(email="src-mgr@example.test", password=None)
    AdminRoleAssignment.objects.create(user=u, role="source_manager")
    return u


@pytest.fixture
def seeker():
    return User.objects.create_user(email="src-seeker@example.test", password=None)


def test_public_list_hides_paused_and_health(sources, seeker):
    for client in (_client(), _client(seeker)):
        rows = client.get(LIST).json()["data"]
        assert [r["slug"] for r in rows] == ["live-board"]
        assert not (HEALTH_FIELDS & set(rows[0]))


def test_public_detail_of_paused_is_404(sources):
    assert _client().get(f"{LIST}paused-board/").status_code == 404
    body = _client().get(f"{LIST}live-board/").json()["data"]
    assert not (HEALTH_FIELDS & set(body))


def test_source_manager_sees_all_with_health(sources, manager):
    rows = _client(manager).get(LIST).json()["data"]
    assert {r["slug"] for r in rows} == {"live-board", "paused-board"}
    assert HEALTH_FIELDS <= set(rows[0])
    assert _client(manager).get(f"{LIST}paused-board/").status_code == 200


def test_admin_role_keeps_access(sources):
    admin = User.objects.create_user(email="src-admin@example.test", password=None, role="admin")
    rows = _client(admin).get(LIST).json()["data"]
    assert len(rows) == 2


def test_manager_writes_are_audited(sources, manager):
    c = _client(manager)
    resp = c.post(LIST, {"name": "New Board", "url": "https://new.example.com"}, format="json")
    assert resp.status_code == 201, resp.content
    slug = resp.json()["data"]["slug"]
    assert c.patch(f"{LIST}{slug}/", {"name": "Renamed Board"}, format="json").status_code == 200
    assert c.delete(f"{LIST}{slug}/").status_code == 200
    actions = list(AuditEvent.objects.filter(actor=manager).values_list("action", flat=True).order_by("id"))
    assert actions == ["sources.create", "sources.update", "sources.deactivate"]
    upd = AuditEvent.objects.get(action="sources.update")
    assert upd.before["name"] == "New Board" and upd.after["name"] == "Renamed Board"
    assert AuditEvent.objects.get(action="sources.deactivate").after["is_active"] is False


def test_manager_can_pause_through_control(sources, manager):
    live, _ = sources
    resp = _client(manager).post(f"/api/v1/admin-api/sources/{live.uuid}/control/", {"action": "pause"}, format="json")
    assert resp.status_code == 200, resp.content
    live.refresh_from_db()
    assert live.is_active is False


def test_others_cannot_write_or_control(sources, seeker):
    live, _ = sources
    moderator = User.objects.create_user(email="src-mod@example.test", password=None)
    AdminRoleAssignment.objects.create(user=moderator, role="job_moderator")
    for user in (seeker, moderator):
        c = _client(user)
        assert c.post(LIST, {"name": "X", "url": "https://x.example.com"}, format="json").status_code == 403
        assert c.patch(f"{LIST}live-board/", {"name": "Y"}, format="json").status_code == 403
        assert c.delete(f"{LIST}live-board/").status_code == 403
        assert c.post(f"/api/v1/admin-api/sources/{live.uuid}/control/", {"action": "pause"}, format="json").status_code == 403
    live.refresh_from_db()
    assert live.is_active is True and live.name == "Live Board"
    assert not AuditEvent.objects.filter(action__startswith="sources.").exists()


def test_public_job_detail_has_no_source_health(sources):
    import datetime
    from apps.jobs.models import Company, Job
    live, _ = sources
    company = Company.objects.create(name="Acme", slug="acme-src", industry="technology", is_active=True)
    Job.objects.create(
        title="Dev", slug="dev-src", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", source_url="https://live.example.com/1",
        source=live, status="active", posted_at=datetime.date(2026, 1, 1),
    )
    body = _client().get("/api/v1/jobs/dev-src/").json()["data"]
    assert body["source"]["slug"] == "live-board"
    assert not (HEALTH_FIELDS & set(body["source"]))
    for other in body.get("also_on_sources") or []:
        assert not (HEALTH_FIELDS & set(other))


def test_update_audit_covers_every_writable_field(sources, manager):
    resp = _client(manager).patch(f"{LIST}live-board/", {"rate_limit_override": 3, "max_jobs_per_run": 50, "adaptive_allowed": False}, format="json")
    assert resp.status_code == 200, resp.content
    row = AuditEvent.objects.get(action="sources.update")
    for field in ("slug", "ats_platform", "adaptive_allowed", "max_jobs_per_run", "rate_limit_override"):
        assert field in row.before and field in row.after
    assert row.after["max_jobs_per_run"] == 50


def test_also_on_sources_lists_only_active(sources):
    import datetime
    from apps.jobs.models import Company, Job
    live, paused = sources
    other = Source.objects.create(name="Other", slug="other-board", url="https://o.example.com", is_active=True)
    company = Company.objects.create(name="Acme2", slug="acme-src2", industry="technology", is_active=True)
    job = Job.objects.create(
        title="Dev2", slug="dev-src2", company=company, location="Cairo", location_type="onsite",
        industry="technology", experience_level="mid", source_url="https://live.example.com/2",
        source=live, status="active", posted_at=datetime.date(2026, 1, 1),
    )
    job.also_on_sources.add(paused, other)
    body = _client().get("/api/v1/jobs/dev-src2/").json()["data"]
    assert [s["slug"] for s in body["also_on_sources"]] == ["other-board"]


def test_create_retries_a_slug_collision(manager, monkeypatch):
    from django.db import IntegrityError
    from apps.jobs.serializers import SourceSerializer
    real_save = SourceSerializer.save
    calls = {"n": 0}

    def flaky(self, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("duplicate slug")
        return real_save(self, **kw)

    monkeypatch.setattr(SourceSerializer, "save", flaky)
    resp = _client(manager).post(LIST, {"name": "Race Board", "url": "https://race.example.com"}, format="json")
    assert resp.status_code == 201, resp.content
    assert resp.json()["data"]["slug"].startswith("race-board-")
    assert AuditEvent.objects.filter(action="sources.create").count() == 1


def test_create_answers_409_when_every_try_collides(manager, monkeypatch):
    from django.db import IntegrityError
    from apps.jobs.serializers import SourceSerializer

    def always(self, **kw):
        raise IntegrityError("duplicate slug")

    monkeypatch.setattr(SourceSerializer, "save", always)
    resp = _client(manager).post(LIST, {"name": "Race Board", "url": "https://race.example.com"}, format="json")
    assert resp.status_code == 409
    assert not Source.objects.filter(url="https://race.example.com").exists()


def test_failed_audit_rolls_back_the_source_write(sources, manager, monkeypatch):
    monkeypatch.setattr("apps.core.audit.record", lambda **kw: None)
    c = _client(manager)
    assert c.post(LIST, {"name": "No Audit", "url": "https://na.example.com"}, format="json").status_code == 503
    assert not Source.objects.filter(url="https://na.example.com").exists()
    assert c.patch(f"{LIST}live-board/", {"name": "Changed"}, format="json").status_code == 503
    assert c.delete(f"{LIST}live-board/").status_code == 503
    live = Source.objects.get(slug="live-board")
    assert live.name == "Live Board" and live.is_active is True


def test_arabic_name_gets_a_slug(manager):
    c = _client(manager)
    first = c.post(LIST, {"name": "لوحة الوظائف", "url": "https://ar1.example.com"}, format="json")
    second = c.post(LIST, {"name": "لوحة أخرى", "url": "https://ar2.example.com"}, format="json")
    assert first.status_code == 201 and second.status_code == 201, (first.content, second.content)
    slugs = {first.json()["data"]["slug"], second.json()["data"]["slug"]}
    assert len(slugs) == 2 and all(slugs)


def test_same_name_twice_in_sequence_gets_two_slugs(manager):
    c = _client(manager)
    first = c.post(LIST, {"name": "Twin Seq", "url": "https://seq1.example.com"}, format="json")
    second = c.post(LIST, {"name": "Twin Seq", "url": "https://seq2.example.com"}, format="json")
    assert first.status_code == 201 and second.status_code == 201, (first.content, second.content)
    assert first.json()["data"]["slug"] != second.json()["data"]["slug"]


import unittest  # noqa: E402
from django.db import connection  # noqa: E402
from django.test import TransactionTestCase  # noqa: E402


@unittest.skipIf(connection.vendor == "sqlite", "needs a database with row-level locks (PostgreSQL)")
class ParallelSourceCreateTests(TransactionTestCase):
    """Two managers add a source with the same name at once: never a 500."""

    def test_same_name_parallel_creates(self):
        import threading
        mgr = User.objects.create_user(email="src-par@example.test", password=None)
        AdminRoleAssignment.objects.create(user=mgr, role="source_manager")
        barrier = threading.Barrier(2)
        out = []

        def worker(n):
            try:
                barrier.wait(timeout=10)
                resp = _client(mgr).post(LIST, {"name": "Twin Board", "url": f"https://twin{n}.example.com"}, format="json")
                out.append((resp.status_code, resp.json().get("data")))
            finally:
                connection.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in (1, 2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        codes = sorted(c for c, _ in out)
        assert len(out) == 2 and all(c in (201, 409) for c in codes), out
        slugs = [d["slug"] for c, d in out if c == 201]
        assert len(slugs) == len(set(slugs)) and slugs
        assert Source.objects.filter(name="Twin Board").count() == len(slugs)
