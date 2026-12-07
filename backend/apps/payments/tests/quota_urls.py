"""URLs used only by test_quotas_enforced.py: views that take a plan unit and then succeed, fail or raise."""
from django.urls import path
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.payments import entitlements as ent


class _Base(APIView):
    permission_classes = [IsAuthenticated, ent.RequiresFeature("cv_tailor", cost=1)]


class Ok(_Base):
    def post(self, request):
        return Response({"ok": True})


class Invalid(_Base):
    def post(self, request):
        return Response({"errors": "bad input"}, status=400)


class Boom(_Base):
    def post(self, request):
        raise RuntimeError("provider down")


class DeniedLater(APIView):
    """The unit is taken first, then a later permission class refuses."""

    class _No(IsAuthenticated):
        def has_permission(self, request, view):
            return False

    permission_classes = [IsAuthenticated, ent.RequiresFeature("cv_tailor", cost=1), _No]

    def post(self, request):
        return Response({"ok": True})


urlpatterns = [
    path("q/ok/", Ok.as_view()),
    path("q/invalid/", Invalid.as_view()),
    path("q/boom/", Boom.as_view()),
    path("q/denied-later/", DeniedLater.as_view()),
]
