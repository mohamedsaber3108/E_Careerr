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
