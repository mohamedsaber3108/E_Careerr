"""A failed sign-in on the public login route leaves one audit row (no password, no token, email hashed)."""
import json

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.core.models import AuditEvent

User = get_user_model()
PW = "Str0ng-pass-123!"
LOGIN = "/api/v1/auth/login/"
BAD = "Wrong-pass-999!"


@pytest.mark.django_db
def test_wrong_password_writes_one_masked_audit_row():
    User.objects.create_user(email="victim@example.test", password=PW, role="jobseeker")
    r = APIClient().post(LOGIN, {"email": "Victim@Example.test", "password": BAD}, format="json")
    assert r.status_code == 400
    rows = AuditEvent.objects.filter(action__startswith="failed login")
    assert rows.count() == 1
    row = rows.get()
    assert row.result == "denied" and row.status_code == 400
    assert row.path == LOGIN and row.method == "POST"
    assert row.actor is None and row.actor_email == ""
    assert row.after == {"email": "v***@example.test"}
    assert row.target.startswith("login:") and len(row.target) == len("login:") + 16
    blob = json.dumps(
        [row.actor_email, row.target, row.reason, row.path, row.before, row.after], default=str
    )
    assert BAD not in blob and "victim@example.test" not in blob.lower()


@pytest.mark.django_db
def test_unknown_email_also_audited_and_success_is_not():
    u = User.objects.create_user(email="ok@example.test", password=PW, role="jobseeker")
    client = APIClient()
    assert client.post(LOGIN, {"email": "nobody@example.test", "password": BAD}, format="json").status_code == 400
    assert AuditEvent.objects.filter(action__startswith="failed login").count() == 1
    ok = client.post(LOGIN, {"email": u.email, "password": PW}, format="json")
    assert ok.status_code == 200
    assert AuditEvent.objects.filter(action__startswith="failed login").count() == 1


@pytest.mark.django_db
def test_malformed_body_does_not_break_login_answer():
    r = APIClient().post(LOGIN, {"password": BAD}, format="json")
    assert r.status_code == 400
    assert AuditEvent.objects.filter(action__startswith="failed login").count() == 1
