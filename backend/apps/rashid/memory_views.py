"""
The user's view of what Rashid remembers (spec 05 task 4). Only the owner can read or delete a note.

GET    /rashid/memory/        {items: [{id, kind, text, created_at}]}
DELETE /rashid/memory/<id>/   forget one note
DELETE /rashid/memory/        forget everything
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.core.flags import FeatureEnabled
from apps.core.role_views import _fail, _ok
from apps.rashid.models import RashidMemory


class MemoryListView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled("rashid")]

    def get(self, request):
        items = RashidMemory.objects.filter(user=request.user)
        return _ok({"items": [{"id": m.pk, "kind": m.kind, "text": m.text, "created_at": m.created_at.isoformat()}
                              for m in items]})

    def delete(self, request):
        n, _ = RashidMemory.objects.filter(user=request.user).delete()
        return _ok({"deleted": n})


class MemoryDetailView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled("rashid")]

    def delete(self, request, memory_id):
        n, _ = RashidMemory.objects.filter(user=request.user, pk=memory_id).delete()
        if not n:
            return _fail("Not found.", "not_found", 404)
        return _ok({"deleted": n})
