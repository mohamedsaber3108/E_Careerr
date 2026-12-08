"""Card retry for failed renewals (dunning charge by saved gateway token). A fake provider only: no live charge."""
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core.models import AdminRoleAssignment, AuditEvent, FeatureFlag
from apps.payments import card_retry, dunning
from apps.payments.models import (DunningAttempt, FinancialAuditLog, Invoice, Order, Package, Payment, Plan,
                                  PaymentMethodToken, PlanPrice, Subscription)
from apps.payments.providers.base import PaymentProvider, ProviderError, ProviderResult

pytestmark = pytest.mark.django_db
User = get_user_model()
PW = "Str0ng-pass-123!"
SECRET_TOKEN = "TOK-super-secret-123456"


@pytest.fixture(autouse=True)
def _plain_static(settings):
    settings.STORAGES = {**settings.STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}


class FakeProvider(PaymentProvider):
    name = "fakegw"
    charge_ok = True
    verify_ok = True
    raise_on_charge = False

    def __init__(self):
        self.charges = []

    def create_payment(self, **kw):  # pragma: no cover
        raise NotImplementedError

    def verify_payment(self, provider_reference):
        return ProviderResult(ok=self.verify_ok, provider_reference=provider_reference, status="paid")

    def parse_webhook(self, **kw):  # pragma: no cover
        raise NotImplementedError

    def saved_method_from_result(self, gateway_result):
        return gateway_result

    def charge_saved_method(self, *, token, amount, currency, reference, idempotency_key, metadata=None):
        self.charges.append({"token": token, "amount": amount, "key": idempotency_key})
        if self.raise_on_charge:
            raise ProviderError("declined")
        return ProviderResult(ok=self.charge_ok, provider_reference=f"gw-{idempotency_key}", status="captured",
                              error="" if self.charge_ok else "card declined")


@pytest.fixture
def fake(monkeypatch):
    prov = FakeProvider()
    monkeypatch.setattr(card_retry, "get_provider", lambda name: prov)
    sent = []

    class FakeMail:
        def send_email(self, **kw):
            sent.append(kw["to_email"])
            return True, ""

    monkeypatch.setattr("apps.emails.service.EmailService", FakeMail)
    prov.mails = sent
    return prov


def _setup(tag="cr", with_token=True):
    user = User.objects.create_user(email=f"{tag}@example.com", password="x")
    pkg = Package.objects.create(name=f"Pro {tag}", slug=f"pkg-{tag}", price_amount=10000, interval="month")
    plan = Plan.objects.create(slug=f"plan-{tag}", name_en="Pro", audience="individual")
    price = PlanPrice.objects.create(plan=plan, package=pkg, interval="month", amount=10000, version=1, is_active=True)
    sub = Subscription.objects.create(
        subject_type="user", subject_id=str(user.pk), plan=plan, price=price, price_version=1, status="past_due",
        current_period_start=timezone.now() - timedelta(days=40), current_period_end=timezone.now() - timedelta(days=2))
    tok = (PaymentMethodToken.objects.create(user=user, provider="fakegw", token_ref=SECRET_TOKEN, brand="visa",
                                             last4="4242", expiry_month=12, expiry_year=timezone.now().year + 2)
           if with_token else None)
    return user, sub, tok


def _on(settings):
    settings.PAYMENTS_ENABLED = True
    FeatureFlag.objects.filter(key="dunning").update(is_enabled=True)


# ── off by default ────────────────────────────────────────────────────────────

def test_switch_off_does_nothing(settings, fake):
    settings.PAYMENTS_ENABLED = True
    _setup()
    assert dunning.run() is None
    assert fake.charges == [] and Order.objects.count() == 0 and DunningAttempt.objects.count() == 0


def test_payments_off_charges_nothing_and_audits(settings, fake):
    settings.PAYMENTS_ENABLED = False
    FeatureFlag.objects.filter(key="dunning").update(is_enabled=True)
    _setup()
    assert dunning.run() is None
    assert fake.charges == [] and Order.objects.count() == 0 and DunningAttempt.objects.count() == 0
    assert fake.mails == []
    assert FinancialAuditLog.objects.filter(action="dunning.charge_skipped_payments_off").exists()


# ── charge, idempotency, verified path ────────────────────────────────────────

def test_success_charges_once_and_activates_through_verified_path(settings, fake):
    _on(settings)
    _user, sub, _tok = _setup()
    old_end = sub.current_period_end
    out = dunning.run()
    assert out["charged"] == 1 and out["sent"] == 0 and fake.mails == []
    assert len(fake.charges) == 1 and fake.charges[0]["amount"] == 10000 and fake.charges[0]["token"] == SECRET_TOKEN
    att = DunningAttempt.objects.get(step=1)
    assert att.charge_result == "succeeded" and att.state == "resolved" and att.idempotency_key == f"dunning-{att.pk}"
    assert fake.charges[0]["key"] == att.idempotency_key
    order = att.charge_order
    assert order.status == "paid" and Payment.objects.get(order=order).status == "succeeded"
    assert Invoice.objects.filter(order=order).exists()
    sub.refresh_from_db()
    assert sub.status == "active" and sub.current_period_end > old_end and sub.order_id == order.pk
    dunning.run()
    assert len(fake.charges) == 1  # nothing charged twice


def test_one_charge_per_attempt_even_if_run_again(settings, fake):
    _on(settings)
    fake.charge_ok = False
    _setup()
    dunning.run()
    dunning.run()
    assert len(fake.charges) == 1
    att = DunningAttempt.objects.get(step=1)
    assert card_retry.charge_attempt(att) == "failed" and len(fake.charges) == 1


def test_failure_gives_no_entitlement_and_next_step_retries(settings, fake):
    _on(settings)
    fake.charge_ok = False
    _user, sub, _tok = _setup()
    out = dunning.run()
    assert out["charged"] == 0 and out["charge_failed"] == 1 and out["sent"] == 1  # reminder mail as before
    sub.refresh_from_db()
    assert sub.status == "past_due"
    first = DunningAttempt.objects.get(step=1)
    assert first.charge_result == "failed" and first.state == "sent"
    assert first.charge_order.status == "failed" and not Invoice.objects.exists()
    second = DunningAttempt.objects.get(step=2)
    assert second.state == "scheduled" and second.charge_result == ""
    # the next scheduled day arrives: a new attempt with a new key charges again
    DunningAttempt.objects.filter(pk=second.pk).update(due_at=timezone.now() - timedelta(minutes=1))
    fake.charge_ok = True
    dunning.run()
    second.refresh_from_db()
    assert second.charge_result == "succeeded" and second.idempotency_key != first.idempotency_key
    assert len(fake.charges) == 2


def test_provider_error_is_a_failed_charge(settings, fake):
    _on(settings)
    fake.raise_on_charge = True
    _setup()
    dunning.run()
    assert DunningAttempt.objects.get(step=1).charge_result == "failed"


def test_unverified_charge_grants_nothing(settings, fake):
    _on(settings)
    fake.verify_ok = False
    _user, sub, _tok = _setup()
    dunning.run()
    sub.refresh_from_db()
    assert sub.status == "past_due" and not Invoice.objects.exists()
    assert DunningAttempt.objects.get(step=1).charge_result == "failed"


def test_revoked_expired_or_missing_token_is_skipped(settings, fake):
    _on(settings)
    _user, sub, tok = _setup()
    tok.revoked_at = timezone.now()
    tok.save()
    out = dunning.run()
    assert fake.charges == [] and out["charged"] == 0 and out["sent"] == 1 and Order.objects.count() == 0
    # expired card
    PaymentMethodToken.objects.update(revoked_at=None, expiry_year=timezone.now().year - 1)
    DunningAttempt.objects.filter(step=2).update(due_at=timezone.now() - timedelta(minutes=1))
    dunning.run()
    assert fake.charges == []
    # no token at all
    _setup("nt", with_token=False)
    dunning.run()
    assert fake.charges == []


def test_in_doubt_charge_blocks_a_second_charge(settings, fake):
    _on(settings)
    _user, sub, _tok = _setup()
    DunningAttempt.objects.create(subscription=sub, step=9, due_at=timezone.now(), charge_result="started")
    dunning.run()
    assert fake.charges == []


# ── capture (token only from a verified paid order) ───────────────────────────

def _paid_order():
    user, sub, _ = _setup("cap", with_token=False)
    from apps.payments import services

    order = services.create_order(user=user, package=sub.price.package)
    pay = Payment.objects.create(order=order, amount=order.total, currency="EGP", provider="fakegw", status="pending")
    services.mark_order_paid(order=order, payment=pay)
    return order, pay


def test_capture_saves_encrypted_token_only_for_paid_order(fake):
    order, pay = _paid_order()
    info = {"token": SECRET_TOKEN, "brand": "visa", "last4": "4242", "expiry_month": 5, "expiry_year": 2031}
    tok = card_retry.capture_after_verified(order, pay, info, "fakegw")
    assert tok is not None and tok.token_ref == SECRET_TOKEN
    with connection.cursor() as cur:
        cur.execute("select token_ref from payments_payment_method_token")
        assert SECRET_TOKEN not in cur.fetchone()[0]
    assert card_retry.capture_after_verified(order, pay, info, "fakegw") is None  # not twice for one order
    assert card_retry.capture_after_verified(order, pay, {"token": ""}, "fakegw") is None


def test_capture_skipped_for_unpaid_order_and_default_provider(fake, monkeypatch):
    order, pay = _paid_order()
    PaymentMethodToken.objects.all().delete()
    order.status = "pending"
    assert card_retry.capture_after_verified(order, pay, {"token": SECRET_TOKEN}, "fakegw") is None
    order.status = "paid"
    monkeypatch.setattr(card_retry, "get_provider", lambda name: __import__(
        "apps.payments.providers.alexbank_provider", fromlist=["x"]).AlexBankProvider())
    assert card_retry.capture_after_verified(order, pay, {"token": SECRET_TOKEN}, "alexbank") is None
    assert PaymentMethodToken.objects.count() == 0


def test_base_provider_defaults_do_not_charge():
    from apps.payments.providers.alexbank_provider import AlexBankProvider

    p = AlexBankProvider()
    assert p.saved_method_from_result(object()) is None
    with pytest.raises(ProviderError):
        p.charge_saved_method(token="t", amount=1, currency="EGP", reference="r", idempotency_key="k")


# ── admin ─────────────────────────────────────────────────────────────────────

def _staff(email, role="admin", extra_roles=()):
    u = User.objects.create_user(email=email, password=PW, role=role)
    u.is_staff = True
    u.save(update_fields=["is_staff"])
    for r in extra_roles:
        AdminRoleAssignment.objects.create(user=u, role=r)
    return u


def _client(user):
    c = Client()
    c.force_login(user)
    return c


def test_token_admin_is_read_only_hides_secret_and_revokes(settings, fake):
    _user, _sub, tok = _setup("adm")
    admin_user = _staff("cr-admin@example.com")
    c = _client(admin_user)
    url = reverse("admin:payments_paymentmethodtoken_changelist")
    r = c.get(url)
    assert r.status_code == 200 and SECRET_TOKEN not in r.content.decode() and "4242" in r.content.decode()
    assert c.get(url, {"q": "adm"}).status_code == 200 and c.get(url, {"provider": "fakegw"}).status_code == 200
    detail = c.get(reverse("admin:payments_paymentmethodtoken_change", args=[tok.pk]))
    assert detail.status_code == 200 and SECRET_TOKEN not in detail.content.decode()
    assert c.get(reverse("admin:payments_paymentmethodtoken_add")).status_code == 403
    r = c.post(url, {"action": "revoke_tokens", "_selected_action": [str(tok.pk)], "post": "yes"}, follow=True)
    assert r.status_code == 200
    tok.refresh_from_db()
    if tok.revoked_at is None:  # a bulk confirmation page may stand in between: confirm it
        r = c.post(url, {"action": "revoke_tokens", "_selected_action": [str(tok.pk)], "post": "yes",
                         "confirm": "yes", "apply": "yes"}, follow=True)
        tok.refresh_from_db()
    assert tok.revoked_at is not None and tok.revoked_by_id == admin_user.pk
    assert AuditEvent.objects.filter(action__startswith="admin.action:revoke_tokens").exists()


def test_token_admin_denied_without_role():
    outsider = _staff("cr-out@example.com", role="user", extra_roles=("tech_operator",))
    assert _client(outsider).get(reverse("admin:payments_paymentmethodtoken_changelist")).status_code in (302, 403)


def test_dunning_queue_shows_charge_attempts(settings, fake):
    _on(settings)
    _setup("q")
    dunning.run()
    c = _client(_staff("cr-admin2@example.com"))
    r = c.get(reverse("admin:payments_dunning"))
    body = r.content.decode()
    assert r.status_code == 200 and "succeeded" in body and SECRET_TOKEN not in body
    assert c.get(reverse("admin:payments_dunningattempt_changelist"), {"charge_result": "succeeded"}).status_code == 200
