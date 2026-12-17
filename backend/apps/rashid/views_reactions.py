"""What the browser needs to know before it watches for a struggling user (spec 11 task 6, R5).

GET /rashid/reactions/config/   {enabled, struggle_seconds}

`enabled` is False when the `rashid_reactions` switch is off for this user, when the user turned Rashid off or set it
to silent, or when Rashid is switched off. The browser then starts no timer and sends no struggle event. The values
are for the signed-in user only and hold no personal data.
"""
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.analytics.taxonomy import EVENTS
from apps.core.flags import is_enabled
from apps.core.role_views import _ok
from apps.rashid import reactions
from apps.rashid.models import RashidReactionConfig


class ReactionConfigView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        prefs = reactions.prefs_for(user)
        spec = EVENTS["step_stuck"]  # both struggle events share the category and the consent purpose
        enabled = bool(
            is_enabled("rashid", user=user)
            and is_enabled(reactions.SWITCH, user=user, default=False)
            and prefs.enabled
            and prefs.talkativeness != "silent"
            and spec.category not in (prefs.muted_categories or [])
            and reactions.has_consent(user, spec.purpose)  # without it the server drops the events: no timers
        )
        return _ok({"enabled": enabled, "struggle_seconds": RashidReactionConfig.get().struggle_seconds})
