"""Spec 07 task 7: what a signed-in customer can do with promotions (all behind the `promotions` switch, OFF)."""
import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.flags import FeatureEnabled

from . import promotions, student_evidence
from .models import Package, Referral, StudentVerification

log = logging.getLogger(__name__)
PERMS = [IsAuthenticated, FeatureEnabled(promotions.FLAG, default=False)]


def _ok(data, code=status.HTTP_200_OK):
    return Response({"success": True, "data": data, "message": "", "errors": None}, status=code)


def _refused(e: promotions.PromotionError, code=status.HTTP_400_BAD_REQUEST):
    return Response({"success": False, "data": None, "message": str(e),
                     "errors": {"code": "refused", "reason": e.reason}}, status=code)


def code_hint(code: str) -> str:
    """Never the whole code: the first 2 characters (none for a code of 3 or fewer) and the length."""
    return f"{code[:2] if len(code) > 3 else ''}*len={len(code)}"


def _report_failed_coupon(request, code: str) -> None:
    """Feed the security summary (P10). Missing module or any error there must not break the preview."""
    try:
        from apps.monitoring.security_summary import record_failed_coupon
    except ImportError:
        return
    try:
        record_failed_coupon(request=request, user=request.user, code_hint=code_hint(code))
    except Exception:  # noqa: BLE001
        log.warning("record_failed_coupon failed", exc_info=True)


class PreviewView(APIView):
    """POST {package, coupon?}: the final price with every rule applied. Writes nothing."""

    permission_classes = PERMS

    def post(self, request):
        pkg = Package.objects.filter(slug=request.data.get("package"), is_active=True).first()
        if pkg is None:
            return Response({"success": False, "data": None, "message": "Unknown package.", "errors": None},
                            status=status.HTTP_404_NOT_FOUND)
        code = str(request.data.get("coupon") or "")
        q = promotions.quote(request.user, pkg, code)
        if code.strip() and not q.ok:
            _report_failed_coupon(request, code.strip())
        return _ok(q.as_dict(pkg.currency))


class TrialOffersView(APIView):
    """GET: the no-card trials this user can start right now (empty when none, so the page shows no button)."""

    permission_classes = PERMS

    def get(self, request):
        return _ok({"offers": [{"code": p.code, "plan": p.plan.slug, "plan_name_en": p.plan.name_en,
                                "plan_name_ar": p.plan.name_ar, "days": int(p.value)}
                               for p in promotions.trial_offers(request.user)]})


class TrialStartView(APIView):
    """POST {code}: start a no-card trial. The plan reverts by itself when the days are up."""

    permission_classes = PERMS

    def post(self, request):
        try:
            sub = promotions.start_trial(request.user, str(request.data.get("code") or ""))
        except promotions.PromotionError as e:
            return _refused(e)
        return _ok({"plan": sub.plan.slug, "ends_at": sub.current_period_end.isoformat()}, status.HTTP_201_CREATED)


def _verification_row(v: StudentVerification) -> dict:
    return {"status": v.status, "institution": v.institution, "has_evidence": v.evidence_ref.startswith("upload:"),
            "expires_at": v.expires_at.isoformat() if v.expires_at else None, "note": v.decision_note,
            "created_at": v.created_at.isoformat()}


class StudentVerificationView(APIView):
    permission_classes = PERMS

    def get(self, request):
        latest = StudentVerification.objects.filter(user=request.user).order_by("-created_at").first()
        return _ok({"verification": _verification_row(latest) if latest else None,
                    "verified": promotions.student_ok(request.user)})

    def post(self, request):
        """multipart: `institution` and `evidence` (PDF, JPG or PNG, 5 MB at most); JSON with a text ref still works."""
        try:
            student_evidence.check_declared_size(request.META)
        except student_evidence.EvidenceError as e:
            return Response({"success": False, "data": None, "message": str(e),
                             "errors": {"code": "refused", "reason": e.code}}, status=e.status)
        ref = str(request.data.get("evidence_ref", "") or "")
        if ref.startswith(student_evidence.PREFIX) or ref == "deleted":
            return _refused(promotions.PromotionError("bad_evidence_ref"))
        saved = None
        try:
            upload = request.FILES.get("evidence")
            if upload is not None:
                saved = student_evidence.save(upload)
                ref = saved
            v = promotions.submit_student_verification(request.user, request.data.get("institution", ""), ref)
        except student_evidence.EvidenceError as e:
            return Response({"success": False, "data": None, "message": str(e),
                             "errors": {"code": "refused", "reason": e.code}}, status=e.status)
        except promotions.PromotionError as e:
            if saved:
                path = student_evidence.path_for(saved)
                if path:
                    student_evidence._remove(path)
            return _refused(e)
        return _ok(_verification_row(v), status.HTTP_201_CREATED)


class MyReferralView(APIView):
    permission_classes = PERMS

    def get(self, request):
        cfg = promotions.referral_settings()
        if not cfg["enabled"]:
            return _ok({"enabled": False})
        mine = Referral.objects.filter(referrer=request.user)
        return _ok({"enabled": True, "code": promotions.code_for(request.user).code,
                    "reward_months": cfg["reward_months"], "both_sides": cfg["both_sides"],
                    "invited": mine.count(), "rewarded": mine.filter(status="rewarded").count(),
                    "months_earned_this_year": promotions._months_rewarded_to(request.user, cfg),
                    "my_claim": ({"status": claim.status} if (claim := Referral.objects.filter(
                        referee=request.user).first()) else None),
                    "yearly_cap_months": cfg["yearly_cap_months"]})


class ReferralClaimView(APIView):
    """POST {code}: a new account says who referred it. The reward comes with its first paid order."""

    permission_classes = PERMS

    def post(self, request):
        try:
            promotions.claim_referral(request.user, str(request.data.get("code") or ""))
        except promotions.PromotionError as e:
            return _refused(e)
        return _ok({"claimed": True}, status.HTTP_201_CREATED)
