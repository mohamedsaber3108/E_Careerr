"""
Report builder (master spec 10.6): pick a dataset, columns or metrics, grouping, a window and a chart.

Everything comes from a fixed whitelist below, so a saved or posted spec can never reach another column. The result
is a small table (at most MAX_ROWS rows) plus the definitions of what was counted. The file for download is made by
the governed export (apps/core/exports.py, kind "report"): reason, step-up, masking, watermark, expiry, audit.

    spec = {"dataset": "users", "group_by": "role", "metrics": ["count"], "columns": [], "days": 30, "chart": "bar"}
"""
from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncMonth
from django.utils import timezone

MAX_ROWS = 5000
MAX_GROUPS = 200
CHARTS = ("none", "bar", "line")


class ReportError(ValueError):
    pass


def _users():
    return get_user_model().objects.filter(is_deleted=False)


def _payments():
    from apps.payments.models import Payment

    return Payment.objects.filter(currency="EGP")


def _jobs():
    from apps.jobs.models import Job

    return Job.objects.all()


def _mask(value):
    from apps.core.exports import mask_email

    return mask_email(value) or ""


# dataset -> permission, queryset, date field, dims (key -> (label, ORM expression or field)),
#            metrics (key -> (label, aggregate, divisor, definition)), detail columns (key -> (label, getter))
DATASETS = {
    "users": {
        "label": "Users", "permission": "users.view", "qs": _users, "date": "created_at",
        "dims": {"role": ("Role", "role"), "status": ("Account status", "status"),
                 "month": ("Signup month", TruncMonth("created_at"))},
        "metrics": {"count": ("Users", Count("id"), 1, "Number of user accounts (deleted accounts excluded).")},
        "columns": {"id": ("ID", lambda o: o.pk), "email": ("Email (masked)", lambda o: _mask(o.email)),
                    "role": ("Role", lambda o: o.role), "status": ("Account status", lambda o: o.status),
                    "created_at": ("Signed up", lambda o: o.created_at.date().isoformat())},
    },
    "payments": {
        "label": "Payments (EGP)", "permission": "finance.view", "qs": _payments, "date": "created_at",
        "dims": {"status": ("Payment status", "status"), "provider": ("Provider", "provider"),
                 "month": ("Month", TruncMonth("created_at"))},
        "metrics": {"count": ("Payments", Count("id"), 1, "Number of payment records."),
                    "amount": ("Amount (EGP)", Sum("amount"), 100, "Sum of payment amounts in EGP, from minor units.")},
        "columns": {"reference": ("Reference", lambda o: o.reference), "status": ("Status", lambda o: o.status),
                    "provider": ("Provider", lambda o: o.provider), "amount": ("Amount (EGP)", lambda o: o.amount / 100),
                    "created_at": ("Created", lambda o: o.created_at.date().isoformat())},
    },
    "jobs": {
        "label": "Jobs", "permission": "jobs.moderate", "qs": _jobs, "date": "created_at",
        "dims": {"quality_state": ("Quality state", "quality_state"), "source": ("Source", "source__name"),
                 "month": ("Month", TruncMonth("created_at"))},
        "metrics": {"count": ("Jobs", Count("id"), 1, "Number of job records.")},
        "columns": {"id": ("ID", lambda o: o.pk), "title": ("Title", lambda o: o.title),
                    "quality_state": ("Quality state", lambda o: o.quality_state),
                    "created_at": ("Created", lambda o: o.created_at.date().isoformat())},
    },
}


def catalogue() -> dict:
    """What the form offers: dataset -> label, dims, metrics, columns."""
    return {k: {"label": d["label"], "permission": d["permission"],
                "dims": {n: v[0] for n, v in d["dims"].items()},
                "metrics": {n: v[0] for n, v in d["metrics"].items()},
                "columns": {n: v[0] for n, v in d["columns"].items()}} for k, d in DATASETS.items()}


def clean_spec(raw: dict) -> dict:
    """Validate a spec against the whitelist. Raises ReportError with a short code."""
    if not isinstance(raw, dict):
        raise ReportError("bad_spec")
    ds = DATASETS.get(raw.get("dataset"))
    if ds is None:
        raise ReportError("bad_dataset")
    group_by = raw.get("group_by") or ""
    if group_by and group_by not in ds["dims"]:
        raise ReportError("bad_group_by")
    pick = lambda key, allowed: [x for x in dict.fromkeys(raw.get(key) or []) if x in allowed]  # noqa: E731
    metrics, columns = pick("metrics", ds["metrics"]), pick("columns", ds["columns"])
    if group_by and not metrics:
        raise ReportError("no_metric")
    if not group_by and not columns:
        raise ReportError("no_column")
    try:
        days = int(raw.get("days") or 30)
    except (TypeError, ValueError):
        raise ReportError("bad_days")
    chart = raw.get("chart") or "none"
    if chart not in CHARTS or (chart != "none" and not group_by):
        raise ReportError("bad_chart")
    return {"dataset": raw["dataset"], "group_by": group_by, "metrics": metrics if group_by else [],
            "columns": [] if group_by else columns, "days": max(1, min(days, 3650)), "chart": chart}


def _label(value):
    if value is None or value == "":
        return "-"
    return value.date().isoformat()[:7] if hasattr(value, "date") else str(value)


def build(spec: dict, now=None) -> dict:
    """Run a clean spec. Returns header, rows, chart data, scope text and the definitions used."""
    spec = clean_spec(spec)
    now = now or timezone.now()
    ds = DATASETS[spec["dataset"]]
    qs = ds["qs"]().filter(**{f"{ds['date']}__gte": now - timedelta(days=spec["days"])})
    out = {"spec": spec, "generated_at": now.isoformat(), "truncated": False,
           "scope": f"{ds['label']}, last {spec['days']} days", "definitions": []}
    if spec["group_by"]:
        dim_label, expr = ds["dims"][spec["group_by"]]
        rows_qs = qs.values(g=F(expr) if isinstance(expr, str) else expr)
        aggs = {f"m_{m}": ds["metrics"][m][1] for m in spec["metrics"]}
        data = list(rows_qs.annotate(**aggs).order_by("g")[:MAX_GROUPS + 1])
        out["truncated"] = len(data) > MAX_GROUPS
        data = data[:MAX_GROUPS]
        out["header"] = [dim_label] + [ds["metrics"][m][0] for m in spec["metrics"]]
        out["rows"] = [[_label(r["g"])] + [round((r[f"m_{m}"] or 0) / ds["metrics"][m][2], 2) if ds["metrics"][m][2] != 1
                                           else (r[f"m_{m}"] or 0) for m in spec["metrics"]] for r in data]
        out["definitions"] = [f"{ds['metrics'][m][0]}: {ds['metrics'][m][3]}" for m in spec["metrics"]]
        if spec["chart"] != "none" and out["rows"]:
            out["chart"] = {"labels": [r[0] for r in out["rows"]],
                            "datasets": [{"label": out["header"][1], "data": [r[1] for r in out["rows"]],
                                          "backgroundColor": "#2DBE92", "borderColor": "#0A3836"}]}
    else:
        cols = spec["columns"]
        items = list(qs.order_by("-pk")[:MAX_ROWS + 1])
        out["truncated"] = len(items) > MAX_ROWS
        out["header"] = [ds["columns"][c][0] for c in cols]
        out["rows"] = [[ds["columns"][c][1](o) for c in cols] for o in items[:MAX_ROWS]]
        out["definitions"] = [f"{ds['columns'][c][0]}: one row per record, newest first" for c in cols][:1]
    out["row_count"] = len(out["rows"])
    return out


def render_pdf(title: str, header: list, rows: list, meta: list[str]) -> bytes:
    """A plain PDF of a finished (already masked) table: title, scope and times, then the rows."""
    import io

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=title[:100])
    styles = getSampleStyleSheet()
    story = [Paragraph(_esc(title), styles["Title"])]
    story += [Paragraph(_esc(m), styles["Normal"]) for m in meta]
    story.append(Spacer(1, 12))
    table = Table([[str(c)[:60] for c in header]] + [[str(c)[:60] for c in r] for r in rows[:MAX_ROWS]], repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0A3836")),
                               ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 8),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.grey)]))
    story.append(table)
    doc.build(story)
    return buf.getvalue()


def _esc(value) -> str:
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:300]
