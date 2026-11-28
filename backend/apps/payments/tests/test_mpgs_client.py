"""MPGS P1 client tests. The HTTP layer is mocked: no network call is made."""
from types import SimpleNamespace

import pytest

from apps.payments.providers import mpgs_client as c
from apps.payments.providers.alexbank_provider import (
    AlexBankConfigError, AlexBankTransportError,
)
from apps.payments.providers.mpgs_operations import (
    create_checkout_session, retrieve_order,
)
from apps.payments.references import is_own_order_id

REF = "C-ORD-20260924-7QK3M9XA"


class FakeResp:
    def __init__(self, data, status=201):
        self._data, self.status_code = data, status

    def json(self):
        return self._data


@pytest.fixture
def cfg(settings):
    settings.PAYMENTS_ENABLED = True
    settings.MPGS_MERCHANT_ID = "TESTMERCH"
    settings.MPGS_API_PASSWORD = "pw-test"
    settings.MPGS_BASE_URL = "https://gw.example.test"
    settings.MPGS_API_VERSION = "100"
    settings.MPGS_SALE_OPERATION = "PAY"
    settings.MPGS_RETURN_URL = "https://jobs.usamif.com/payment/result"
    return settings


@pytest.fixture
def order():
    return SimpleNamespace(reference=REF, total=25000, currency="EGP",
                           package=SimpleNamespace(name="Pro plan"))


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def fake_post(url, **kw):
        seen.append(("POST", url, kw))
        return FakeResp({"result": "SUCCESS", "session": {"id": "SESSION0001", "extra": 1},
                         "successIndicator": "abc123", "brandNewField": {"x": 1}})

    def fake_get(url, **kw):
        seen.append(("GET", url, kw))
        return FakeResp({"id": REF, "result": "SUCCESS", "status": "CAPTURED",
                         "totalCapturedAmount": 250, "unknown": [1, 2]}, 200)

    monkeypatch.setattr(c.requests, "post", fake_post)
    monkeypatch.setattr(c.requests, "get", fake_get)
    return seen


def test_session_request_body_and_auth(cfg, order, calls):
    s = create_checkout_session(order)
    method, url, kw = calls[0]
    assert url == "https://gw.example.test/api/rest/version/100/merchant/TESTMERCH/session"
    assert kw["auth"] == ("merchant.TESTMERCH", "pw-test")
    body = kw["json"]
    assert body["apiOperation"] == "INITIATE_CHECKOUT"
    assert body["interaction"]["operation"] == "PAY"
    assert "PURCHASE" not in str(body)
    assert body["interaction"]["returnUrl"] == "https://jobs.usamif.com/payment/result"
    assert body["order"] == {"id": REF, "amount": "250.00", "currency": "EGP",
                             "description": "Pro plan"}
    assert (s.session_id, s.success_indicator) == ("SESSION0001", "abc123")


def test_operation_comes_from_config(cfg, order, calls):
    cfg.MPGS_SALE_OPERATION = "AUTHORIZE"
    create_checkout_session(order)
    assert calls[0][2]["json"]["interaction"]["operation"] == "AUTHORIZE"


def test_amount_comes_from_the_server_order_only(cfg, order, calls):
    order.total = 12345
    create_checkout_session(order)
    assert calls[0][2]["json"]["order"]["amount"] == "123.45"


def test_unknown_fields_ignored_and_missing_optionals_ok(cfg, calls, monkeypatch):
    o = retrieve_order(REF)
    assert calls[0][1].endswith(f"/merchant/TESTMERCH/order/{REF}")
    assert (o.result, o.status, o.total_captured_amount) == ("SUCCESS", "CAPTURED", "250")
    assert o.currency == ""  # missing optional field, no crash
    monkeypatch.setattr(c.requests, "get", lambda *a, **k: FakeResp({"result": "SUCCESS"}, 200))
    assert retrieve_order(REF).status == ""


@pytest.mark.parametrize("missing", ["MPGS_MERCHANT_ID", "MPGS_API_PASSWORD", "MPGS_BASE_URL"])
def test_missing_env_gives_clear_error_and_no_call(cfg, order, calls, missing):
    setattr(cfg, missing, "")
    with pytest.raises(AlexBankConfigError, match=missing):
        create_checkout_session(order)
    with pytest.raises(AlexBankConfigError, match=missing):
        retrieve_order(REF)
    assert calls == []


def test_payments_disabled_refuses_and_no_call(cfg, order, calls):
    cfg.PAYMENTS_ENABLED = False
    with pytest.raises(AlexBankConfigError):
        create_checkout_session(order)
    with pytest.raises(AlexBankConfigError):
        retrieve_order(REF)
    assert calls == []


def test_wrong_letter_order_is_refused_and_no_call(cfg, order, calls):
    order.reference = "E-ORD-20260924-7QK3M9XA"
    with pytest.raises(Exception):
        create_checkout_session(order)
    assert calls == []


@pytest.mark.parametrize("oid,ok", [
    (REF, True),
    ("C-PAY-00001234", True),
    ("E-ORD-20260924-7QK3M9XA", False),   # wrong site letter
    ("c-ord-20260924-7qk3m9xa", False),   # lower case
    ("C-ORD-2026 0924-7QK3M9XA", False),  # space
    ("C-" + "A" * 40, False),             # too long
    ("", False), (None, False),
])
def test_is_own_order_id(cfg, oid, ok):
    assert is_own_order_id(oid) is ok


def test_gateway_error_is_typed_and_hides_secrets(cfg, order, monkeypatch):
    monkeypatch.setattr(c.requests, "post", lambda *a, **k: FakeResp(
        {"result": "ERROR", "error": {"cause": "INVALID_REQUEST", "explanation": "bad field"}}, 400))
    with pytest.raises(AlexBankTransportError) as e:
        create_checkout_session(order)
    assert "pw-test" not in str(e.value)


def test_non_json_answer_is_typed_error(cfg, order, monkeypatch):
    class Bad:
        status_code = 502

        def json(self):
            raise ValueError("no json")

    monkeypatch.setattr(c.requests, "post", lambda *a, **k: Bad())
    with pytest.raises(AlexBankTransportError):
        create_checkout_session(order)
