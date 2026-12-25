# Design

**Models (app `career`).** `JobTrack` (user, title, resume, conditions JSON, is_active). `ApplicationKit` (user, job, track, status: `draft, needs_input, ready, approved, sent, cancelled`, content JSON, content_hash, credits_used). `KitClaim` (kit, text, evidence_type, evidence_id, state). `RashidAction` (user, kind, level, target, reason, credits, undo_until, undone_at). The evidence types reuse `intelligence/evidence.py`.

**Pipeline.** 1) load the profile, the job's clean text (spec 15) and the form's questions; 2) one call for a structured plan: which evidence answers which requirement; 3) one call to write CV changes and the letter from that plan; 4) one call for form answers, only when there are questions; 5) a code check that every claim has evidence, no number is new and no date changed; 6) on failure, one repair try, then ask the user. Masking (`intelligence/pii.py`) runs before each call.

**Credits.** A kit has one weight (`application_kit`, start at 10). Charged after success, refunded on failure, as the engine already does. The user sees the price before starting.

**Approval.** `POST /career/kits/{id}/approve/` takes the `content_hash` the user saw. The send step reads the stored content and refuses a different hash. The model has no tool that sends; the send step is a normal endpoint.

**Standing permission (R13).** `ApplyMandate` (user, track, conditions, daily_max, min_match, text version, granted_at, expires_at, paused_at). A scheduled job, not the model, picks ready kits, checks the mandate and conditions again, waits out the hour and calls the same send step with the stored hash. Row lock per user and day for the maximum. It reads `employer_posting`; a job without one can never enter this path, and a test proves it. New consent purpose in `legal/consent_purposes.py`; the text waits for the lawyer.

**Levels.** Add `level` to `ToolDefinition` beside `is_consequential`; default to "waits for your press" for any tool that does not declare one. A test fails when a tool has no declared level.

**Extension.** Pass the approved answers through the existing token flow. It fills and stops. It never presses submit and never uploads anywhere except the open form.

**Budget (R9).** `notifications/budget.py`, one row per user and day, taken with a conditional update. Security, payment and interview-time messages are exempt.

**Switches.** `application_desk`, `job_tracks`, `rashid_followup`, `rashid_activity_page`, `auto_send` (all OFF).
