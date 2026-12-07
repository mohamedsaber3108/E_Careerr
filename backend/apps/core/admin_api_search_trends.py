"""P01: search trends API under /admin-api/search-trends/ (switch `search_trends`, default OFF).

GET  /admin-api/search-trends/?days=7|30&region=&language=       reports.view
GET  /admin-api/search-trends/export/?...                        reports.view + step-up, CSV, capped, audited
POST /admin-api/search-trends/summary/ {days, region, language}  reports.view + admin.copilot: an AI draft, not saved

The numbers come from apps.core.search_trends (counts of normalised queries, never a user, IP or session).
The AI summary reads only those counts, goes through the AI gateway, and is returned to the person who asked as a
draft. It is not stored and not shown to anyone else; the request is audited.
"""
from __future__ import annotations

import csv

from django.db import transaction
from django.http import HttpResponse
from rest_framework import status
from rest_framework.views import APIView

from apps.accounts.mfa import RequiresStepUp
from apps.core import rbac, search_trends as st
from apps.core.audit import AuditWriteFailed, record, record_strict
from apps.core.exports import safe_cell
from apps.core.flags import FeatureEnabled
from apps.core.role_views import _audit_down, _body, _fail, _ok

GATE = FeatureEnabled(st.FLAG, default=False)
VIEW = rbac.HasAdminPermission("reports.view")
AI = rbac.HasAdminPermission("admin.copilot")
EXPORT_MAX_ROWS = 1000


def _params(source):
    try:
        days = int(source.get("days") or 7)
    except (TypeError, ValueError):
        return None, _fail("days must be 7 or 30.", "bad_param", status.HTTP_400_BAD_REQUEST, "days")
    if days not in st.DAYS_CHOICES:
        return None, _fail("days must be 7 or 30.", "bad_param", status.HTTP_400_BAD_REQUEST, "days")
    region = str(source.get("region") or "")
    language = str(source.get("language") or "")
    if region and region not in st.REGIONS:
        return None, _fail("Unknown region.", "bad_param", status.HTTP_400_BAD_REQUEST, "region")
    if language and language not in st.LANGUAGES:
        return None, _fail("Language must be ar or en.", "bad_param", status.HTTP_400_BAD_REQUEST, "language")
    return (days, region, language), None


class SearchTrendsView(APIView):
    permission_classes = [GATE, VIEW]

    def get(self, request):
        p, err = _params(request.query_params)
        if err:
            return err
        return _ok(st.compute(*p))


class SearchTrendsExportView(APIView):
    permission_classes = [GATE, VIEW, RequiresStepUp]

    def get(self, request):
        p, err = _params(request.query_params)
        if err:
            return err
        data = st.compute(*p)
        rows = []
        zero = {r["query"]: r["count"] for r in data["zero_results"]}
        rising = {r["query"]: r for r in data["rising"]}
        for r in data["top"]:
            rr = rising.get(r["query"])
            rows.append([r["query"], r["count"], r["zero_results"],
                         "" if rr is None else ("new" if rr["is_new"] else f'{rr["change_pct"]}%')])
        for q, n in zero.items():
            if not any(x[0] == q for x in rows):
                rows.append([q, "", n, ""])
        rows = rows[:EXPORT_MAX_ROWS]
        try:
            with transaction.atomic():
                record_strict(request=request, action="search_trends.export", target="search_trends", result="allowed",
                              status_code=200, reason="CSV export",
                              after={"days": data["days"], "region": data["region"], "language": data["language"],
                                     "rows": len(rows)})
        except AuditWriteFailed:
            return _audit_down()
        resp = HttpResponse(content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = 'attachment; filename="search-trends.csv"'
        w = csv.writer(resp)
        w.writerow(["query", "searches", "zero_result_searches", "change_vs_previous_period"])
        w.writerow([f"# last {data['days']} days; region {data['region']}; language {data['language']}; "
                    f"queries seen fewer than {data['min_count']} times are left out", "", "", ""])
        for row in rows:
            w.writerow([safe_cell(v) for v in row])
        return resp


SUMMARY_SYSTEM = (
    "You are a labour-market analyst for USAM Career, a job platform in Egypt and the Gulf. You get counts of what "
    "job seekers searched for in the last period, against the period before. Write 4 to 6 short bullet points for the "
    "admin team: what is rising, what finds no jobs (a gap in supply), and one suggested action. Use only the numbers "
    "given. Do not guess about individuals: the data has no individuals. Reply in the language the admin asks for."
)


class SearchTrendsSummaryView(APIView):
    permission_classes = [GATE, VIEW, AI]

    def post(self, request):
        body = _body(request)
        p, err = _params(body)
        if err:
            return err
        lang = "Arabic" if body.get("answer_language") == "ar" else "English"
        data = st.compute(*p)
        if not (data["top"] or data["zero_results"] or data["rising"]):
            return _fail("There is not enough search data to summarise yet.", "no_data", status.HTTP_409_CONFLICT)
        lines = [f"Period: last {data['days']} days. Region: {data['region']}. Language: {data['language']}."]
        lines += [f"top: {r['query']} ({r['count']}, {r['zero_results']} found nothing)" for r in data["top"][:15]]
        lines += [f"no results: {r['query']} ({r['count']})" for r in data["zero_results"][:15]]
        lines += [f"rising: {r['query']} ({r['count']}, " + ("new" if r["is_new"] else f"{r['change_pct']}% up") + ")"
                  for r in data["rising"][:15]]
        from apps.intelligence import gateway
        from apps.intelligence.llm_plugin import LLMRequest

        req = LLMRequest(prompt="\n".join(lines) + f"\n\nAnswer in {lang}.", system_prompt=SUMMARY_SYSTEM,
                         max_tokens=500, temperature=0.3, operation="search_trends_summary",
                         user_id=request.user.pk)
        try:
            resp = gateway.generate(req, feature="search_trends_summary")
        except gateway.AIGatewayError:
            record(request=request, action="search_trends.summarise", target="search_trends", result="error",
                   status_code=503, reason="ai_unavailable")
            return _fail("The AI assistant is not available right now.", "ai_unavailable",
                         status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            with transaction.atomic():
                record_strict(request=request, action="search_trends.summarise", target="search_trends",
                              result="allowed", status_code=200,
                              after={"days": data["days"], "region": data["region"], "language": data["language"],
                                     "model": (resp.model or "")[:100]})
        except AuditWriteFailed:
            return _audit_down()
        # A draft for the person who asked. Nothing is saved and nothing is published.
        return _ok({"ai_draft": True, "text": (resp.content or "").strip()[:3000], "model": resp.model or ""})
