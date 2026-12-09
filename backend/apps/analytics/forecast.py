"""Small forecaster for daily counts (ADM-23). Pure Python, no stored data, no new dependency.

Method: seasonal naive with a 7-day season. The forecast for a day is the value seen on the same weekday one
week earlier (for horizons over 7 days the last week repeats). The prediction interval is the point forecast
plus or minus z times the spread (standard deviation) of the in-sample errors of that same rule.
It refuses to forecast when there are fewer than MIN_SAMPLES days of history, and says so.
"""
from __future__ import annotations

from math import sqrt

SEASON = 7
MIN_SAMPLES = 28  # four full weeks; below this the weekly pattern and the error spread are not trustworthy
Z = 1.28  # 80% interval, normal approximation
METHOD = "seasonal_naive"


def _point(history: list[float], step: int) -> float:
    """Seasonal naive value `step` days (1-based) after the end of `history`."""
    return float(history[len(history) - SEASON + ((step - 1) % SEASON)])


def _spread(history: list[float]) -> float:
    errors = [history[i] - history[i - SEASON] for i in range(SEASON, len(history))]
    mean = sum(errors) / len(errors)
    # shortcut: the error of seasonal naive is a difference of two days, so this spread is about
    # sqrt(2) times the day-level noise. It is kept as is because it is what the rule really misses by.
    return sqrt(sum((e - mean) ** 2 for e in errors) / max(1, len(errors) - 1))


def refusal(n: int, minimum: int = MIN_SAMPLES) -> dict:
    return {"ok": False, "n": n, "min_samples": minimum, "method": METHOD, "reason": "not_enough_history"}


def forecast(history: list[float], horizon: int, minimum: int = MIN_SAMPLES) -> dict:
    """Forecast `horizon` days after the end of `history`. Returns {"ok": False, ...} below the minimum sample."""
    n = len(history)
    minimum = max(minimum, SEASON * 2)
    if n < minimum:
        return refusal(n, minimum)
    sd = _spread(history)
    rows = []
    for step in range(1, horizon + 1):
        p = _point(history, step)
        rows.append({"step": step, "point": round(p, 2), "low": round(max(0.0, p - Z * sd), 2),
                     "high": round(p + Z * sd, 2)})
    return {"ok": True, "n": n, "min_samples": minimum, "method": METHOD, "spread": round(sd, 3),
            "level": 80, "rows": rows}


def backtest(history: list[float], horizon: int, minimum: int = MIN_SAMPLES) -> dict:
    """Hide the last `horizon` days, forecast them from what came before, and set them beside the actual values."""
    train, actual = history[:-horizon], history[-horizon:]
    res = forecast(train, horizon, minimum)
    if not res["ok"]:
        return res
    for row, a in zip(res["rows"], actual):
        row["actual"] = a
        row["inside"] = row["low"] <= a <= row["high"]
    res["inside_share"] = round(sum(r["inside"] for r in res["rows"]) / len(res["rows"]), 3)
    return res
