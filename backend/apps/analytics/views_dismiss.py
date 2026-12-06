"""POST /api/v1/analytics/recommendation-dismiss/ {job_id}: the user hides a recommended job.

Stores the existing RecommendationFeedback signal "dismiss" (the ranker already hides these jobs) and
emits JOB_DISMISSED for the funnel (spec 08 R2.2 "skip"). Kill switch: `recommendation_dismiss`
(code default ON, so it only turns the action off when a row says OFF)."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import FeatureEnabled
from apps.events.emitter import emit
from apps.events.types import JOB_DISMISSED
from apps.jobs.models import Job
from apps.users.feedback_service import record_feedback


class RecommendationDismissView(APIView):
    permission_classes = [IsAuthenticated, FeatureEnabled("recommendation_dismiss", default=True)]

    def post(self, request):
        job_id = request.data.get("job_id") if isinstance(request.data, dict) else None
        try:
            job = Job.objects.filter(pk=job_id).first() if job_id else None
        except (ValueError, TypeError):
            job = None
        if job is None:
            return Response({"success": False, "message": "Job not found."}, status=404)
        if not record_feedback(request.user.pk, job.pk, "dismiss"):
            return Response({"success": False, "message": "Could not save."}, status=500)
        try:
            emit(event_type=JOB_DISMISSED, category="job", user=request.user, target_type="job",
                 target_id=str(job.pk), data={"surface": "recommendations"}, request=request)
        except Exception:
            pass
        return Response({"success": True, "data": {"dismissed": True}})
