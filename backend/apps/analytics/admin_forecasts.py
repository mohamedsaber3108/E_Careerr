"""Forecast page (ADM-23): actual against forecast for four daily metrics. Read only, table only.

Same gate as the other analytics pages (switch analytics_console, permission reports.view).
"""
from __future__ import annotations

from django.contrib import admin
from django.template.response import TemplateResponse
from django.utils import translation
from django.utils.translation import gettext_lazy as _

from apps.analytics import dictionary, forecast, forecasts
from apps.analytics.admin_pages import register_admin_view, register_page


def _forecasts(request):
    try:
        horizon = int(request.GET.get("horizon") or 7)
    except ValueError:
        horizon = 7
    if horizon not in forecasts.HORIZONS:
        horizon = forecasts.HORIZONS[0]
    data = forecasts.build(horizon)
    ar = (translation.get_language() or "en").startswith("ar")
    for m in data["metrics"]:
        d = dictionary.BY_KEY.get(m["metric"])
        m["label"] = (d.label_ar if ar else d.label_en) if d else m["metric"]
    ctx = {**admin.site.each_context(request), "title": _("Forecasts"), "data": data, "horizon": horizon,
           "horizons": forecasts.HORIZONS, "method": forecast.METHOD, "min_samples": forecast.MIN_SAMPLES}
    return TemplateResponse(request, "admin/analytics/forecasts.html", ctx)


register_admin_view("analytics-forecasts/", _forecasts, name="analytics_forecasts", permission="reports.view")
register_page("monitoring", title_en="Forecasts", title_ar="التوقعات", icon="trending_up",
              url_name="admin:analytics_forecasts", permission="reports.view")
