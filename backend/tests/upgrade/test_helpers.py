"""Patch 05: local prices, the sending gate, invented facts."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from apps.career.apply_gate import Candidate, Mandate, decide
from apps.career.claim_check import new_facts
from apps.payments import fx

NOW = datetime(2026, 12, 24, 9, tzinfo=timezone.utc)
M = Mandate(granted_at=NOW - timedelta(days=1), expires_at=NOW + timedelta(days=59))
C = Candidate(on_platform=True, job_open=True, already_applied=False, match=82, company_id="7", place="Cairo",
              work_mode="hybrid", salary_max=None, unsourced_claims=0, open_questions=0, has_company_task=False,
              approved_hash="h", current_hash="h", announced_at=NOW - timedelta(hours=2))


def test_it_sends_only_when_everything_holds():
    assert decide(M, C, 0, NOW) == ("send", "ok")


@pytest.mark.parametrize("m,c,sent,expected", [
    ({}, {"on_platform": False}, 0, ("stop", "external_job")),
    ({"paused": True}, {}, 0, ("stop", "paused")),
    ({"expires_at": NOW}, {}, 0, ("stop", "permission_expired")),
    ({}, {"already_applied": True}, 0, ("stop", "already_applied")),
    ({}, {"match": None}, 0, ("stop", "below_match")),
    ({"blocked_companies": frozenset({"7"})}, {}, 0, ("stop", "company_blocked")),
    ({"places": frozenset({"Giza"})}, {}, 0, ("stop", "place_not_allowed")),
    ({"min_salary": 9000}, {"salary_max": 8000}, 0, ("stop", "below_salary")),
    ({"min_salary": 9000}, {}, 0, ("ask", "salary_not_stated")),
    ({}, {"has_company_task": True}, 0, ("ask", "company_task")),
    ({}, {"open_questions": 1}, 0, ("ask", "form_question")),
    ({}, {"unsourced_claims": 1}, 0, ("ask", "claim_without_source")),
    ({}, {"current_hash": "x"}, 0, ("ask", "content_changed")),
    ({}, {}, 3, ("wait", "daily_max")),
    ({}, {"announced_at": NOW - timedelta(minutes=59)}, 0, ("wait", "cancel_window")),
    ({}, {"announced_at": None}, 0, ("wait", "cancel_window")),
])
def test_every_reason_not_to_send(m, c, sent, expected):
    assert decide(replace(M, **m), replace(C, **c), sent, NOW) == expected


@pytest.mark.parametrize("value,rule,out", [
    ("278.4", "nearest_9", "279"), ("4.2", "nearest_9", "9"), ("4180", "nearest_x99", "4199"),
    ("54870", "nearest_1000", "55000"), ("12.71", "nearest_0.90", "12.90"), ("11.21", "nearest_0.09", "11.19"),
    ("468.6", "whole", "469"),
])
def test_rounding(value, rule, out):
    assert fx.round_price(D(value), rule) == D(out)


def test_decimals_and_refusals():
    assert fx.local_price(299, "JPY", D("156.8"), "whole") == 469          # no decimals: 469 yen is 469
    assert fx.local_price(299, "INR", D("93.3"), "nearest_9") == 27900
    assert fx.local_price(299, "USD", None, "none") == 299
    with pytest.raises(ValueError):
        fx.local_price(299, "EGP", D("53.85"), "none")
    with pytest.raises(fx.RateUnavailable):
        fx.local_price(299, "INR", None, "nearest_9")


def test_rate_rules():
    assert fx.must_hold(D("90"), D("100")) and not fx.must_hold(D("90"), D("98")) and fx.must_hold(None, D("0"))
    assert not fx.rate_is_usable(NOW - timedelta(days=8), NOW) and fx.rate_is_usable(None, NOW, manual=True)


def test_invented_numbers_and_tools_are_caught():
    cv = "Accountant, 2021 to 2024. Closed monthly books in Excel for ٣ branches."
    assert new_facts("Closed books for 3 branches in Excel since 2021", [cv]) == {"numbers": [], "skills": []}
    bad = new_facts("Raised profit by 35% using Power BI", [cv])
    assert bad["numbers"] == ["35"] and [s.lower() for s in bad["skills"]] == ["power bi"]
