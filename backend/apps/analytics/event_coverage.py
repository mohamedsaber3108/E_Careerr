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
    ("skip", "job_dismissed", "server", "backend/apps/analytics/product_events.py", "JOB_DISMISSED"),
    ("apply_click", "apply_clicked", "client", "frontend/src/pages/JobDetail.tsx", 'track("apply_clicked"'),
    ("apply_confirmed", "job_applied", "server", "backend/apps/jobs/views.py", '"source": "submit_application"'),
    ("cv_tailor", "cv_tailored", "client", "frontend/src/components/TailorResumePanel.tsx", 'track("cv_tailored"'),
    ("rashid_message", "ai_message_sent", "server", "backend/apps/rashid/views.py", "AI_MESSAGE_SENT"),
    ("interview_session", "interview_started", "client", "frontend/src/pages/InterviewPractice.tsx",
     "track('interview_started'"),
    ("upgrade_view", "upgrade_viewed", "client", "frontend/src/components/UpgradePrompt.tsx", 'track("upgrade_viewed"'),
    ("checkout_start", "checkout_started", "server", "backend/apps/payments/funnel.py", 'emit_funnel("checkout_started"'),
    ("payment_success", "payment_succeeded", "server", "backend/apps/analytics/signals.py", "PAYMENT_SUCCEEDED"),
    # SHC-17: the 5 events added to reach the 17 minimum, derived from the existing taxonomy (the row names none).
    ("signup", "user_registered", "server", "backend/apps/accounts/views.py", "event_type=USER_REGISTERED"),
    ("first_login", "first_login", "server", "backend/apps/analytics/product_events.py", "T.FIRST_LOGIN"),
    ("profile_completed", "profile_completed", "server", "backend/apps/analytics/product_events.py",
     "T.PROFILE_COMPLETED"),
    ("search", "search_performed", "server", "backend/apps/search/views.py", "event_type=SEARCH_PERFORMED"),
    ("interview_completed", "interview_session_completed", "server", "backend/apps/analytics/product_events.py",
     "T.INTERVIEW_SESSION_COMPLETED"),
]

# Events that record money or a user's rights are written on the server, never from the browser.
# payment_succeeded and payment_verified carry a dedupe_key so a retry cannot count twice; checkout_started
# does not (a user may start checkout more than once). Rights events (consent change, data export, erasure) have no
# emitter yet: SHC-17 leaves them out of the 17 and lists them here for the next slice.
SERVER_ONLY_MONEY = {"checkout_started", "payment_succeeded"}
RIGHTS_EVENTS_NOT_YET_EMITTED = ("consent_changed", "data_export_requested", "account_erased")

KNOWN_GAPS: set = set()
