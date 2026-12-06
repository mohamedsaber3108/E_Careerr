"""Spec 07 task 3/4: what the signed-in user (and their company) may use right now."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import entitlements as ent


class MyEntitlementsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        snapshots = [ent.snapshot(s, hide_unapproved=True) for s in ent.subjects_for_user(request.user)]
        return Response({"success": True, "data": {"subjects": snapshots}, "message": "", "errors": None})
