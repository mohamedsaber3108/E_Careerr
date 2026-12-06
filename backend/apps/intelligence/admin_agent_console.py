"""Console endpoints for the admin AI agent (spec 05 task 7).

GET  copilot/tools/    the tools the signed-in admin may use, by class
GET  copilot/duties/   the duties the admin may read, with their latest report
POST copilot/duties/   run one duty now: {"duty": "scraping_health"}; produces a report only

Server-side: MFA + `admin.copilot` permission, the `admin_agent` kill switch, then the duty's
own permission. Every run is audited.
"""
from __future__ import annotations

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core import rbac
from apps.core.audit import record
from apps.core.flags import FeatureEnabled
from apps.intelligence import admin_agent


class _Base(APIView):
    permission_classes = [rbac.HasAdminPermission("admin.copilot"), FeatureEnabled(admin_agent.FLAG_KEY, default=False)]


class AgentToolsView(_Base):
    def get(self, request):
        return Response({"tools": admin_agent.tools_for(request.user)})


class AgentDutiesView(_Base):
    def get(self, request):
        duties = [{"key": k, "title": t, "permission": p}
                  for k, (t, p, _fn) in admin_agent.DUTIES.items() if rbac.has_admin_permission(request.user, p)]
        return Response({"duties": duties})

    def post(self, request):
        key = str(request.data.get("duty") or "")
        duty = admin_agent.DUTIES.get(key)
        if duty is None:
            return Response({"detail": "Unknown duty."}, status=status.HTTP_400_BAD_REQUEST)
        if not rbac.has_admin_permission(request.user, duty[1]):
            record(request=request, actor=request.user, action="admin_agent.duty", target=key, result="denied",
                   status_code=403, reason=f"missing:{duty[1]}")
            return Response({"detail": "Admin permission required."}, status=status.HTTP_403_FORBIDDEN)
        report = admin_agent.build_duty_report(key)
        record(request=request, actor=request.user, action="admin_agent.duty", target=key, result="allowed")
        return Response({"duty": key, "report": report})
