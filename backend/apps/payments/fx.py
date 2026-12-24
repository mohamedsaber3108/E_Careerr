"""Local price from the dollar price (spec 16). Never from the Egyptian price: Egypt is a price of its own.

Amounts are integers in the smallest unit of the currency. Money never touches a float.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

DECIMALS = {"JPY": 0, "KRW": 0, "VND": 0, "CLP": 0, "BHD": 3, "JOD": 3, "KWD": 3, "OMR": 3, "TND": 3}  # the rest: 2
MAX_AGE = timedelta(days=7)
MAX_DAILY_MOVE = Decimal("0.10")


class RateUnavailable(Exception):
    """No fresh approved rate: show the dollar price instead of a wrong local one."""


def decimals(currency: str) -> int:
    return DECIMALS.get(currency.upper(), 2)


def to_minor(amount: Decimal, currency: str) -> int:
    return int((amount * 10 ** decimals(currency)).quantize(Decimal(1), ROUND_HALF_UP))


def to_major(minor: int, currency: str) -> Decimal:
    return Decimal(minor) / 10 ** decimals(currency)


def _nearest(value: Decimal, step: Decimal, ending: Decimal) -> Decimal:
    """The number closest to `value` among ending, ending + step, ending + 2 steps ..."""
    n = ((value - ending) / step).quantize(Decimal(1), ROUND_HALF_UP)
    return max(ending, n * step + ending)


def round_price(value: Decimal, rule: str) -> Decimal:
    d = Decimal
    rules = {
        "none": lambda v: v,
        "whole": lambda v: max(d(1), v.quantize(d(1), ROUND_HALF_UP)),
        "nearest_9": lambda v: _nearest(v, d(10), d(9)),
        "nearest_x99": lambda v: _nearest(v, d(100), d(99)),
        "nearest_1000": lambda v: _nearest(v, d(1000), d(1000)),
        "nearest_0.90": lambda v: _nearest(v, d(1), d("0.90")),
        "nearest_0.09": lambda v: _nearest(v, d("0.10"), d("0.09")),
    }
    return rules[rule](value)


def rate_is_usable(fetched_at, now, manual: bool = False) -> bool:
    return manual or (fetched_at is not None and now - fetched_at <= MAX_AGE)


def must_hold(old: Decimal | None, new: Decimal) -> bool:
    """A jump above 10% in a day waits for a person; the last approved rate stays in use."""
    return new <= 0 or (old is not None and abs(new - old) / old > MAX_DAILY_MOVE)


def local_price(usd_minor: int, currency: str, units_per_usd: Decimal | None, rule: str) -> int:
    if currency == "USD":
        return usd_minor
    if currency == "EGP":
        raise ValueError("Egypt has its own price list; never convert to EGP")
    if not units_per_usd or units_per_usd <= 0:
        raise RateUnavailable(currency)
    return to_minor(round_price(to_major(usd_minor, "USD") * units_per_usd, rule), currency)
