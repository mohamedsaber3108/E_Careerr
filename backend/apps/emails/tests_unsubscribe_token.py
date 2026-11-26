"""
F6: unsubscribe links need a signed token; a plain user id does nothing.
"""
import pytest
from django.core import signing

from apps.emails.views import UNSUBSCRIBE_SALT, unsubscribe_token


def _user(email):
    from django.contrib.auth import get_user_model

    return get_user_model().objects.create_user(email=email, password="TestPass123!", role="jobseeker")


def _unsubscribed(user):
    from apps.legal.models import MarketingPreference

    pref = MarketingPreference.objects.filter(user=user).first()
    return bool(pref and pref.unsubscribed_at)


@pytest.mark.django_db
def test_signed_link_unsubscribes(client):
    user = _user("u1@test.com")
    resp = client.get(f"/emails/unsubscribe/{unsubscribe_token(user)}/")
    assert resp.status_code == 200
    assert _unsubscribed(user) is True
    from apps.legal.services import can_send_marketing
    assert can_send_marketing(user, "email") is False


@pytest.mark.django_db
def test_plain_id_is_refused(client):
    user = _user("u2@test.com")
    resp = client.get(f"/emails/unsubscribe/{user.pk}/")
    assert resp.status_code == 400
    assert _unsubscribed(user) is False


@pytest.mark.django_db
def test_forged_token_is_refused(client):
    user = _user("u3@test.com")
    other = _user("u4@test.com")
    good = unsubscribe_token(user)
    forged = good.replace(str(user.pk), str(other.pk), 1)
    assert client.get(f"/emails/unsubscribe/{forged}/").status_code == 400


@pytest.mark.django_db
def test_expired_token_is_refused(client, monkeypatch):
    user = _user("u5@test.com")
    token = unsubscribe_token(user)
    real_unsign = signing.TimestampSigner.unsign

    def old(self, value, max_age=None):
        return real_unsign(self, value, max_age=-1)

    monkeypatch.setattr(signing.TimestampSigner, "unsign", old)
    assert client.get(f"/emails/unsubscribe/{token}/").status_code == 400


@pytest.mark.django_db
def test_malformed_token_is_refused(client):
    assert client.get("/emails/unsubscribe/not-a-token/").status_code == 400


@pytest.mark.django_db
def test_valid_token_for_unknown_user_is_404(client):
    token = signing.TimestampSigner(salt=UNSUBSCRIBE_SALT).sign("999999")
    assert client.get(f"/emails/unsubscribe/{token}/").status_code == 404


def test_token_uses_its_own_salt():
    assert UNSUBSCRIBE_SALT == "emails.unsubscribe"
