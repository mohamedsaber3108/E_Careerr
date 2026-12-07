"""
P09: who may see and pay a company's billing.

A company plan, its add-ons, orders and invoices belong to the COMPANY, never to the employer user who clicked buy.
Billing roles are the team roles `owner` and `admin` (EmployerTeamMember.ROLE_CHOICES has no separate billing role;
adding one needs an employers migration, so it is left to the owner). Recruiters, hiring managers and viewers get
403. A removed member (inactive team row) has no company at all, so they lose billing access with it.
"""
from __future__ import annotations

BILLING_ROLES = ("owner", "admin")


def company_and_role(user):
    """(company, role) for an employer user, or (None, None)."""
    from apps.employers.views import _resolve_company_and_role

    return _resolve_company_and_role(user)


def billing_company(user):
    """The company this user may bill for, or None (not a member, removed, or not a billing role)."""
    company, role = company_and_role(user)
    return company if company is not None and role in BILLING_ROLES else None


def can_see_company_billing(user, company_id) -> bool:
    company = billing_company(user)
    return company is not None and company_id is not None and company.pk == company_id
