"""Spec 13 R7: spend anomaly and plan-margin alerts, and the admin form for their thresholds."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.core.models import AdminNotification
from apps.intelligence import alerts
from apps.intelligence.models import AICostDaily, AIGatewayConfig, AIUsage

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture(autouse=True)
def _delivered(monkeypatch):
    """Capture e-mail delivery: a notification of severity high or critical is delivered once when it is created."""
    sent = []
    monkeypatch.setattr("apps.core.admin_notifications.deliver_notification", lambda row: sent.append(row.dedupe_key))
    return sent


def _history(days=4, cost="1.0"):
    today = timezone.now().date()
    for i in range(1, days + 1):
        AICostDaily.objects.create(day=today - timedelta(days=i), feature="rashid_chat", cost_usd=Decimal(cost))


def _today(cost, feature="rashid_chat"):
    AIUsage.objects.create(provider="openai_compat", model_id="m", task="chat", feature=feature,
                           tokens_in=1, tokens_out=1, cost_usd=Decimal(cost))


def test_anomaly_alert_is_raised_once_per_day_and_emailed(_delivered):
    _history(days=4, cost="1.0")  # average 1.0 USD a day
    _today("10.0", feature="cv_parse")

    assert alerts.check_anomaly() is True
    assert alerts.check_anomaly() is True  # the next hourly run counts it again, it is not a second alert

    row = AdminNotification.objects.get(dedupe_key=f"ai:anomaly:{timezone.now():%Y%m%d}")
    assert (row.category, row.severity, row.count) == ("ai", "high", 2)
    assert "10.00 USD" in row.title and "Cv parse" in row.body
    assert _delivered == [row.dedupe_key]  # e-mailed once, not every hour


@pytest.mark.parametrize("today_cost,days", [("4.0", 4), ("0", 4), ("10.0", 2)])
def test_anomaly_alert_needs_a_big_jump_and_enough_history(today_cost, days):
    _history(days=days, cost="1.0")
    if Decimal(today_cost) > 0:
        _today(today_cost)
    assert alerts.check_anomaly() is False  # below the 5 USD floor, no spend, or fewer than 3 days of history
    assert not AdminNotification.objects.filter(dedupe_key__startswith="ai:anomaly").exists()


def test_the_multiplier_decides_when_the_average_is_high():
    _history(days=4, cost="10.0")  # average 10 USD: 3x = 30, well over the 5 USD floor
    _today("25.0")
    assert alerts.check_anomaly() is False  # 2.5x is not enough
    _today("10.0")
    assert alerts.check_anomaly() is True  # 35 USD is 3.5x


def test_zero_floor_and_empty_history_alert_on_any_spend():
    _history(days=3, cost="0")
    AIGatewayConfig.objects.create(anomaly_min_usd=Decimal("0"))
    _today("0.5")
    assert alerts.check_anomaly() is True
    row = AdminNotification.objects.get(dedupe_key__startswith="ai:anomaly")
    assert "almost no spend" in row.title


def test_anomaly_uses_the_admins_numbers():
    _history(days=4, cost="1.0")
    _today("4.0")
    AIGatewayConfig.objects.create(anomaly_multiplier=Decimal("2"), anomaly_min_usd=Decimal("3"))
    assert alerts.check_anomaly() is True  # 4 USD is 4x the average and over the 3 USD floor


def _margin_rows(monkeypatch):
    rows = [
        {"plan": "pro", "users": 10, "cost_usd": Decimal("40"), "currency": "EGP", "revenue": Decimal("1000.00"),
         "margin": Decimal("50.00"), "margin_pct": Decimal("5.0")},
        {"plan": "plus", "users": 5, "cost_usd": Decimal("1"), "currency": "EGP", "revenue": Decimal("500.00"),
         "margin": Decimal("400.00"), "margin_pct": Decimal("80.0")},
        {"plan": "free", "users": 50, "cost_usd": Decimal("9"), "currency": "", "revenue": None,
         "margin": None, "margin_pct": None},
    ]
    monkeypatch.setattr("apps.intelligence.costs.plan_margin", lambda since, until: rows)


def test_margin_alert_only_for_plans_below_the_threshold(monkeypatch, _delivered):
    _margin_rows(monkeypatch)

    assert alerts.check_margins() == 1  # pro 5.0% < 20%; plus is fine; free has no known margin

    row = AdminNotification.objects.get(dedupe_key=f"ai:margin:pro:{timezone.now():%Y%m}")
    assert (row.category, row.severity, row.entity_ref) == ("ai", "high", "plan:pro")
    assert "estimate" in row.body.lower() and "5.0%" in row.title
    assert _delivered == [row.dedupe_key]
    assert not AdminNotification.objects.filter(dedupe_key__contains="margin:plus").exists()
    assert not AdminNotification.objects.filter(dedupe_key__contains="margin:free").exists()


def test_margin_alert_with_a_real_plan_price_and_cost_rows(_delivered):
    from apps.payments.models_catalogue import Plan, PlanPrice

    plan = Plan.objects.create(slug="tight", name_en="tight")
    PlanPrice.objects.create(plan=plan, interval="month", amount=3000, currency="USD", is_active=True)  # 30 USD
    user = User.objects.create_user(email="margin-user@example.test", password=None)
    yesterday = timezone.now().date() - timedelta(days=1)
    AICostDaily.objects.create(day=yesterday, user=user, plan="tight", feature="f", cost_usd=Decimal("29"))

    assert alerts.check_margins() == 1  # revenue 30, cost 29: about 3.3% margin
    assert alerts.check_margins() == 1  # the next day's run is the same alert, not a second one

    row = AdminNotification.objects.get(dedupe_key=f"ai:margin:tight:{timezone.now():%Y%m}")
    assert row.count == 2 and "3.3%" in row.title
    assert _delivered == [row.dedupe_key]


def test_a_high_alert_sends_a_real_email_to_the_on_call_contacts(monkeypatch, mailoutbox):
    from apps.monitoring.models import OnCallContact

    monkeypatch.undo()  # the autouse patch hides delivery; this test wants the real one
    OnCallContact.objects.create(name="Owner", email="owner@example.test", is_active=True)
    _history(days=4, cost="1.0")
    _today("10.0")

    alerts.check_anomaly()
    alerts.check_anomaly()

    assert len(mailoutbox) == 1  # one e-mail for the day, not one per hourly run
    assert mailoutbox[0].to == ["owner@example.test"] and "AI spend today" in mailoutbox[0].subject


def test_run_can_choose_which_checks_to_make(monkeypatch):
    _margin_rows(monkeypatch)
    assert alerts.run(anomaly=False) == {"anomaly": False, "margins": 1}
    assert alerts.run(margins=False) == {"anomaly": False, "margins": 0}


def test_margin_alert_can_be_turned_off(monkeypatch):
    _margin_rows(monkeypatch)
    AIGatewayConfig.objects.create(margin_alert_pct=Decimal("0"))
    assert alerts.check_margins() == 0
    assert not AdminNotification.objects.filter(dedupe_key__startswith="ai:margin").exists()


def test_a_resolved_alert_is_not_raised_or_emailed_again(_delivered):
    _history(days=4, cost="1.0")
    _today("10.0")
    alerts.check_anomaly()
    key = f"ai:anomaly:{timezone.now():%Y%m%d}"
    AdminNotification.objects.filter(dedupe_key=key).update(status="resolved")

    assert alerts.check_anomaly() is False  # the admin resolved today's alert: nothing new, no e-mail
    assert AdminNotification.objects.filter(dedupe_key=key).count() == 1
    assert _delivered == [key]


def test_alert_text_uses_readable_feature_names_and_points_to_the_cost_centre():
    _history(days=4, cost="1.0")
    _today("10.0", feature="cv_parse")
    alerts.check_anomaly()
    row = AdminNotification.objects.get(dedupe_key__startswith="ai:anomaly")
    assert "Cv parse 10.00" in row.body and "UTC" in row.body and "ai-costs" in row.body


def test_admin_form_rounds_values_and_keeps_other_gateway_settings(client):
    from django.urls import reverse

    _boss(client)
    AIGatewayConfig.objects.create(enabled=True, no_pii_mode=True)
    client.post(reverse("admin:ai_config"), {
        "action": "save_alert_thresholds", "reason": "round", "anomaly_multiplier": "2.555",
        "anomaly_min_usd": "1", "margin_alert_pct": "9.96"})
    cfg = AIGatewayConfig.objects.get()
    assert (cfg.anomaly_multiplier, cfg.margin_alert_pct) == (Decimal("2.56"), Decimal("10.0"))
    assert cfg.enabled is True and cfg.no_pii_mode is True


def test_one_failing_check_does_not_stop_the_other(monkeypatch):
    _margin_rows(monkeypatch)
    monkeypatch.setattr(alerts, "check_anomaly", lambda now=None: 1 / 0)
    result = alerts.run()
    assert result["anomaly"] is False and result["margins"] == 1


def test_the_beat_task_runs_both_checks(monkeypatch):
    from apps.intelligence.tasks import check_ai_cost_alerts

    _margin_rows(monkeypatch)
    result = check_ai_cost_alerts()
    assert result == {"anomaly": False, "margins": 1}


def _boss(client):
    boss = User.objects.create_user(email="alert-boss@example.test", password=None)
    boss.is_staff, boss.is_superuser = True, True
    boss.save(update_fields=["is_staff", "is_superuser"])
    client.force_login(boss)


def test_admin_saves_thresholds_with_a_reason_and_an_audit_row(client):
    from django.urls import reverse

    from apps.core.models import AuditEvent

    _boss(client)
    AIGatewayConfig.objects.create(enabled=True)
    url = reverse("admin:ai_config")

    page = client.get(url)
    assert page.status_code == 200 and b"alert-thresholds" in page.content

    before = AuditEvent.objects.filter(action="ai.alert_thresholds").count()
    r = client.post(url, {"action": "save_alert_thresholds", "reason": "tune alerts", "anomaly_multiplier": "4",
                          "anomaly_min_usd": "12.5", "margin_alert_pct": "15"})
    assert r.status_code == 302
    cfg = AIGatewayConfig.objects.get()
    assert (cfg.anomaly_multiplier, cfg.anomaly_min_usd, cfg.margin_alert_pct) == (
        Decimal("4"), Decimal("12.50"), Decimal("15.0"))
    event = AuditEvent.objects.filter(action="ai.alert_thresholds").order_by("-pk").first()
    assert AuditEvent.objects.filter(action="ai.alert_thresholds").count() == before + 1
    assert event.reason == "tune alerts" and event.before["anomaly_multiplier"] == "3.00"
    assert event.after["anomaly_multiplier"] == "4.00"  # rounded to the column, so the audit matches the database


@pytest.mark.parametrize("field,value", [("anomaly_multiplier", "1"), ("anomaly_multiplier", "abc"),
                                         ("anomaly_min_usd", "-1"), ("margin_alert_pct", "101"),
                                         ("margin_alert_pct", "NaN")])
def test_admin_rejects_bad_numbers_and_keeps_the_old_ones(client, field, value):
    from django.urls import reverse

    _boss(client)
    AIGatewayConfig.objects.create(enabled=True)
    good = {"anomaly_multiplier": "4", "anomaly_min_usd": "12", "margin_alert_pct": "15"}
    client.post(reverse("admin:ai_config"), {"action": "save_alert_thresholds", "reason": "x", **good, field: value})
    cfg = AIGatewayConfig.objects.get()
    assert (cfg.anomaly_multiplier, cfg.anomaly_min_usd, cfg.margin_alert_pct) == (
        Decimal("3"), Decimal("5"), Decimal("20"))
