"""POST /api/v1/analytics/events/ - consent-checked client event ingestion."""
import structlog
from django.core.cache import cache
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.analytics.taxonomy import ANALYTICS, MAX_BATCH, TaxonomyError, validate_event
from apps.events.emitter import emit
import logging

logger = logging.getLogger(__name__)

logger = structlog.get_logger()

DROPPED_COUNTER_KEY = "analytics:events_dropped_no_consent"
REACTION_EVENTS_PER_POST = 3  # Rashid is asked about the first events of a post only: each ask costs queries


def has_consent(request, purpose: str) -> bool:
    """Latest cookie-consent snapshot of the user, or of the anonymous visitor
    session, must grant the purpose. No snapshot means no consent. Anonymous
    visitors are only ever accepted for the analytics purpose."""
    from apps.legal.models import CookieConsent

    if request.user.is_authenticated:
        qs = CookieConsent.objects.filter(user=request.user)
    else:
        key = request.session.session_key
        if purpose != ANALYTICS or not key:
            return False
        qs = CookieConsent.objects.filter(session_key=key, user__isnull=True)
    latest = qs.order_by("-created_at").first()
    return bool(latest and (latest.categories or {}).get(purpose) is True)


@extend_schema(tags=["Analytics"])
class EventIngestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = APIView.authentication_classes
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analytics_events"

    def post(self, request):
        events = request.data.get("events") if isinstance(request.data, dict) else None
        if not isinstance(events, list) or not events or len(events) > MAX_BATCH:
            return Response({"success": False, "message": "Invalid batch."}, status=400)

        validated = []
        for item in events:
            if not isinstance(item, dict):
                return Response({"success": False, "message": "Invalid event."}, status=400)
            try:
                spec, props = validate_event(item.get("name"), item.get("properties"))
            except TaxonomyError as exc:
                return Response({"success": False, "message": str(exc)}, status=400)
            validated.append((item["name"], spec, props))

        # The request already counted as one hit; the other events count too, so a batch cannot get around the limit.
        from apps.core.throttle_cost import charge_extra

        wait = charge_extra(request, self, len(validated) - 1)
        if wait is not None:
            resp = Response({"success": False, "message": "Too many events. Try again later."}, status=429)
            resp["Retry-After"] = str(int(wait) + 1)
            return resp

        accepted = dropped = 0
        taken = []  # (name, properties) of the events that passed consent, for Rashid
        consent_cache = {}
        for name, spec, props in validated:
            if spec.purpose not in consent_cache:
                consent_cache[spec.purpose] = has_consent(request, spec.purpose)
            if not consent_cache[spec.purpose]:
                dropped += 1
                continue
            target_id = str(props.get(spec.target_key, ""))[:100] if spec.target_key else ""
            emit(
                event_type=name,
                category=spec.category,
                user=request.user,
                target_type=spec.category if target_id else "",
                target_id=target_id,
                data={**props, "origin": "client"},  # lets dashboards tell browser events from server ones
                request=request,
            )
            accepted += 1
            taken.append((name, props))

        if dropped:
            try:
                cache.add(DROPPED_COUNTER_KEY, 0, None)
                cache.incr(DROPPED_COUNTER_KEY, dropped)
            except Exception:  # counter is best effort
                logger.warning("views_events.post: suppressed error", exc_info=True)
            logger.info("analytics_events_dropped_no_consent", count=dropped)
        if not accepted:
            return Response(status=204)
        data = {"accepted": accepted, "dropped": dropped}
        reaction = self._reaction(request, taken)
        if reaction:
            data["reaction"] = reaction
        return Response({"success": True, "data": data}, status=202)

    @staticmethod
    def _reaction(request, taken):
        """Spec 11 task 5: the first reaction Rashid has for the accepted events, or None. It goes back in this
        response (the polling path) and to the user's open sockets (the push path); the id lets the client show it once.
        One request gives at most one reaction, and any failure here never fails the event post."""
        if not request.user.is_authenticated:
            return None
        try:
            from apps.core.flags import is_enabled
            from apps.rashid import reactions

            if not is_enabled(reactions.SWITCH, user=request.user, default=False):
                return None  # the default: one flag read, no consent, prefs or rule queries per event
            # The page's own language wins; the browser header is only the fallback.
            page = request.data.get("language")
            if page not in ("ar", "en"):
                page = request.headers.get("Accept-Language", "").lower()[:2]
            language = "ar" if page == "ar" else "en"
            # One query picks the events that have an active rule, so page and job views in front of a
            # celebration cannot push it out of the bound.
            from apps.rashid.models import RashidReactionRule

            with_rule = set(RashidReactionRule.objects.filter(
                is_active=True, event__in={name for name, _ in taken}).values_list("event", flat=True))
            asked = [item for item in taken if item[0] in with_rule][:REACTION_EVENTS_PER_POST]
            for name, props in asked:
                found = reactions.react(request.user, name, props, language=language, channel="poll")
                if found:
                    reactions.deliver(request.user, found)
                    return found
        except Exception:
            logger.warning("analytics_reaction_failed", exc_info=True)
        return None
