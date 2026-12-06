"""Spec 07 task 3: AI credits gate the Rashid routes. Weights come from the admin-editable setting."""
import pytest
from django.urls import reverse

from apps.payments import entitlements as ent
from apps.payments.models import PricingSetting
from apps.payments.tests.gating_support import exhaust, refused, seed_catalogue, switch, used

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(user):
    seed_catalogue()
    return user


def _post(client):
    return client.post(reverse("rashid:rashid-tool-execute"), {"tool": "x", "context": {}}, format="json")


def test_off_by_default_changes_nothing(auth_client, world):
    before = exhaust(world, "ai_credits")
    r = _post(auth_client)
    assert not refused(r)
    assert used(world, "ai_credits") == before  # nothing counted while the switch is off


def test_on_refuses_with_upgrade_body_when_out_of_credits(auth_client, world):
    switch(True)
    exhaust(world, "ai_credits")
    r = _post(auth_client)
    assert r.status_code == 402
    errors = r.json()["errors"]
    assert errors["code"] == "upgrade_required" and errors["feature"] == "ai_credits"
    assert errors["reason"] == "limit_reached"


def test_on_counts_the_admin_weight(auth_client, world):
    switch(True)
    PricingSetting.objects.filter(key="ai_credit_weights").update(value_json={"rashid_message": 7})
    _post(auth_client)
    assert used(world, "ai_credits") == 7


def test_conversation_message_route_is_gated(auth_client, world):
    switch(True)
    exhaust(world, "ai_credits")
    from apps.rashid.models import RashidConversation

    conv = RashidConversation.objects.create(user=world)
    r = auth_client.post(reverse("rashid:conversations-send-message", args=[conv.id]), {"message": "hi"}, format="json")
    assert r.status_code == 402


def test_consume_user_helper_matches_the_route(world):
    switch(True)
    ent.consume_user(world, "ai_credits", action="rashid_message")
    assert used(world, "ai_credits") == 1
