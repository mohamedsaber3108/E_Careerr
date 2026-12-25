# Design
**Badge.** Do not use `JobApplication.first_response_at` as it is: `save()` fills it on the first status change, so "viewed" counts as a response today (`employers/models.py:284-289`). Add `first_reply_at` for real replies and compute the badge nightly from it. "Viewed" is not a reply; interview, rejection with a reason, or a message is. Store numerator, denominator and window so support can explain it. Extends `company_insight.py`.

**Reasons.** `rejection_reason` on `JobApplication` and `TrackerCard` with the same 6 keys: skill missing, experience level, place or mode, pay, position filled, stronger candidates. Free text goes only to the employer's team.

**Ad check.** Code rules plus one model call for wording. Qualified count is rounded down and hidden under 10.

**Blind view.** A serializer that lists allowed fields; a test fails when a new profile field appears in it without a decision.

**Booking.** `InterviewSlot` with a unique booking and a row lock; `.ics` by the `icalendar` package (BSD-2). No calendar account connection.

**Consent.** Two new purposes in `legal/consent_purposes.py`: `talent_sharing` and `intro_calls`. Text waits for the owner's lawyer; switch OFF.

**Switches.** `reply_badge`, `ad_quality_check`, `finalist_sharing`, `blind_intro`, `intro_slots` (OFF).
