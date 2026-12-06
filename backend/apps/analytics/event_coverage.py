"""Where every event of spec 08 requirement 2.2 is emitted (checked by tests_event_coverage).

Each row: (spec name, stored event_type, origin, file that emits it relative to the repo root, marker text
that must appear in that file). origin "client" events also need a taxonomy entry; "server" events are
emitted with apps.events.emitter.emit. A row with file None is a known gap and must say why.
"""
from __future__ import annotations

COVERAGE = [
    ("login", "user_logged_in", "server", "backend/apps/accounts/views.py", "USER_LOGGED_IN"),
    ("job_view", "job_viewed", "client", "frontend/src/pages/JobDetail.tsx", 'track("job_viewed"'),
    ("save", "job_saved", "server", "backend/apps/jobs/views.py", "JOB_SAVED"),
    ("skip", "job_dismissed", "server", None, "No skip or dismiss action exists in the product UI or API yet; "
     "JOB_DISMISSED is declared in apps/events/types.py and never emitted. Add the emit with the feature."),
    ("apply_click", "apply_clicked", "client", "frontend/src/pages/JobDetail.tsx", 'track("apply_clicked"'),
    ("apply_confirmed", "job_applied", "server", "backend/apps/jobs/views.py", '"source": "submit_application"'),
    ("cv_tailor", "cv_tailored", "client", "frontend/src/components/TailorResumePanel.tsx", 'track("cv_tailored"'),
    ("rashid_message", "ai_message_sent", "server", "backend/apps/rashid/views.py", "AI_MESSAGE_SENT"),
    ("interview_session", "interview_started", "client", "frontend/src/pages/InterviewPractice.tsx",
     "track('interview_started'"),
    ("upgrade_view", "upgrade_viewed", "client", "frontend/src/components/UpgradePrompt.tsx", 'track("upgrade_viewed"'),
    ("checkout_start", "checkout_started", "server", "backend/apps/analytics/signals.py", "CHECKOUT_STARTED"),
    ("payment_success", "payment_succeeded", "server", "backend/apps/analytics/signals.py", "PAYMENT_SUCCEEDED"),
]

KNOWN_GAPS = {"skip"}
