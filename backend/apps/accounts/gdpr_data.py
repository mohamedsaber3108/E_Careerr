"""One registry of the personal data the platform stores about a user (GDPR export and erasure, spec 10 / AUDIT 12.14).

The export (`collect_user_data`) and the erasure (`erase_user_data`) are both driven by `CATEGORIES`, so they cover the
same set by construction. `tests_gdpr_lifecycle.py` checks that every model with a user link is either listed here or
named in `NOT_PERSONAL` with a reason, so a new model cannot be forgotten silently.

Actions
- delete:    the rows (and their files) are removed.
- anonymise: the row stays for analytics, finance or legal needs; personal fields are blanked and the user link is
             either cleared (nullable) or points at the anonymised user row, which holds no personal data.
- keep:      finance records the law requires; they point at the anonymised user row.

Staff-side notes, admin audit rows and other people's records that merely mention the user are outside this registry;
see docs/go-live/RETENTION.md.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

DELETE, ANONYMISE, KEEP = "delete", "anonymise", "keep"
ANON_EMAIL = "deleted_{id}@anonymized.local"


@dataclass(frozen=True)
class Category:
    key: str
    model: str                      # "app_label.ModelName"
    action: str                     # delete | anonymise | keep
    fk: tuple[str, ...] = ("user",)  # fields that link the row to the user
    blank: dict = field(default_factory=dict)       # anonymise: field -> replacement
    exclude_export: tuple[str, ...] = ()             # secrets that are never exported
    children: tuple[tuple[str, str], ...] = ()       # (export key, related manager) exported inside each row
    note: str = ""


CATEGORIES: tuple[Category, ...] = (
    # --- profile, CVs and files
    Category("user_profile", "users.UserProfile", DELETE),
    Category("career_profile", "career.CareerProfile", DELETE),
    Category("career_skills", "career.CareerUserSkill", DELETE),
    Category("career_learning", "career.CareerLearning", DELETE),
    Category("talent_score", "career.TalentScore", DELETE),
    Category("career_brain", "career.CareerBrain", DELETE),
    Category("career_goals", "career.CareerGoal", DELETE),
    Category("onboarding_progress", "career.OnboardingProgress", DELETE),
    Category("career_interview_sessions", "career.InterviewSession", DELETE),
    Category("interview_sessions", "interviews.InterviewSession", DELETE),
    Category("resumes", "resume.Resume", DELETE),
    Category("resume_profile_sections", "resume.ProfileSection", DELETE),
    Category("skill_verifications", "resume.SkillVerification", DELETE),
    Category("assessment_attempts", "assessment.AssessmentAttempt", DELETE),
    Category("skill_badges", "assessment.SkillBadge", DELETE),
    Category("salary_benchmarks", "salary.SalaryBenchmark", DELETE),
    Category("salary_insights", "salary.SalaryInsight", DELETE, fk=("user",)),
    Category("salary_alerts", "salary.SalaryAlert", DELETE),
    Category("github_connection", "core.GitHubConnection", DELETE, exclude_export=("access_token", "refresh_token")),
    Category("portfolio_analyses", "core.PortfolioAnalysis", DELETE),
    # --- cover letters
    Category("cover_letters", "career.CoverLetter", DELETE),
    # --- applications: the employer keeps the count and status, not the candidate's documents or answers
    Category("job_applications", "employers.JobApplication", ANONYMISE,
             blank={"cv_snapshot": "", "custom_form_responses": {}}),
    Category("apply_clicks", "jobs.ApplyClick", DELETE),
    Category("tracker_cards", "jobs.TrackerCard", DELETE),
    # --- saved items, alerts, recommendations
    Category("saved_jobs", "users.SavedJob", DELETE),
    Category("job_alerts", "users.Alert", DELETE),
    Category("job_match_scores", "users.JobMatchScore", DELETE),
    Category("recommendation_feedback", "users.RecommendationFeedback", DELETE),
    # --- Rashid
    Category("rashid_profile", "rashid.RashidProfile", DELETE),
    Category("rashid_conversations", "rashid.RashidConversation", DELETE, children=(("messages", "messages"),)),
    Category("rashid_memory", "rashid.RashidMemory", DELETE),
    Category("rashid_story_bank", "rashid.RashidStoryBank", DELETE),
    Category("rashid_usage", "rashid.RashidUsage", DELETE),
    Category("rashid_reaction_prefs", "rashid.RashidReactionPrefs", DELETE),
    Category("rashid_reaction_log", "rashid.RashidReactionLog", DELETE),
    # --- notifications and mail
    Category("notifications", "users.Notification", DELETE),
    Category("user_notifications", "notifications.UserNotification", DELETE),
    Category("notification_preferences", "notifications.NotificationPreference", DELETE),
    Category("email_log", "emails.EmailLog", ANONYMISE,
             blank={"recipient": "removed@anonymized.local", "subject": "", "error_message": ""}, fk=("user",)),
    # Email Center: a campaign or invitation row keeps its counts, but the person behind it is removed.
    Category("email_center_recipients", "emails.CenterRecipient", ANONYMISE,
             blank={"user": None, "email": "removed@anonymized.local", "name": "", "message_id": ""}),
    Category("email_center_invitations", "emails.CenterInvitation", ANONYMISE, fk=("accepted_user",),
             blank={"accepted_user": None, "email": "removed@anonymized.local", "name": ""}),
    # A pasted or uploaded address list holds other people's addresses and names. It is purged after 30 days
    # (center_service.purge_import_batches) and its entries for an erased address are blanked in _erase_email_center.
    # Here only the staff member who made the import is unlinked.
    Category("email_center_import_batches", "emails.ContactImportBatch", ANONYMISE, fk=("created_by",),
             blank={"created_by": None}),
    # --- analytics and usage logs
    Category("event_log", "events.EventLog", ANONYMISE,
             blank={"user": None, "usam_id": None, "dedupe_key": None, "ip_address": None, "user_agent": "",
                   "session_id": "", "data": {}}),
    Category("activity_log", "core.ActivityLog", ANONYMISE, blank={"user": None, "metadata": {}}),
    Category("ai_usage", "intelligence.AIUsage", ANONYMISE, blank={"user": None}),
    Category("ai_cost_daily", "intelligence.AICostDaily", ANONYMISE, blank={"user": None}),
    Category("ai_batch_jobs", "intelligence.AIBatchJob", DELETE),
    Category("ai_semantic_cache", "intelligence.AISemanticCacheEntry", DELETE),
    Category("ai_semantic_cache_hits", "intelligence.AISemanticCacheHit", ANONYMISE, blank={"user": None}),
    Category("prompt_usage", "intelligence.PromptUsage", ANONYMISE, blank={"user": None, "error_message": ""}),
    # --- employer side
    Category("employer_profile", "employers.EmployerProfile", ANONYMISE,
             blank={"job_title": "", "phone": "", "verification_note": "", "verification_decision_note": ""}),
    Category("employer_team_membership", "employers.EmployerTeamMember", DELETE),
    Category("candidate_rankings", "employers.CandidateRanking", DELETE),
    Category("talent_discoveries", "employers.TalentDiscovery", DELETE),
    Category("talent_pool_entries", "employers.TalentPoolCandidate", DELETE),
    Category("company_claims", "jobs.CompanyClaim", ANONYMISE, fk=("claimant",),
             blank={"document": "", "evidence": {}, "review_note": "", "claimant_email_domain": ""}),
    # --- account plumbing
    Category("extension_tokens", "accounts.ExtensionToken", DELETE, exclude_export=("token_hash", "token_prefix")),
    Category("staff_mfa", "accounts.StaffMFA", DELETE, exclude_export=("secret", "backup_code_hashes")),
    Category("email_addresses", "account.EmailAddress", DELETE),
    Category("social_accounts", "socialaccount.SocialAccount", DELETE, exclude_export=("extra_data",)),
    Category("admin_notes_about_user", "core.AdminUserNote", DELETE, note="staff notes about this user"),
    Category("winback_targets", "analytics.WinbackTarget", DELETE),
    Category("daily_picks", "analytics.DailyPick", DELETE),                       # P10
    Category("daily_plan", "analytics.DailyPlanItem", DELETE),                    # spec 14 E2
    Category("monthly_report", "analytics.MonthlyReport", DELETE),                # FT-18
    Category("campaign_deliveries", "notifications.CampaignDelivery", DELETE),    # P10
    Category("problem_reports", "monitoring.Issue", ANONYMISE, fk=("reporter",),  # P10 "report a problem"
             blank={"reporter": None, "report_text": "", "page_url": ""}),
    # --- consent, legal and privacy requests: evidence is kept, network identifiers are removed
    Category("policy_acceptances", "legal.PolicyAcceptance", ANONYMISE, blank={"ip_address": None, "user_agent": ""}),
    Category("consent_records", "legal.ConsentRecord", ANONYMISE, blank={"ip_address": None}),
    Category("cookie_consents", "legal.CookieConsent", ANONYMISE, blank={"ip_address": None, "session_key": ""}),
    Category("marketing_preferences", "legal.MarketingPreference", DELETE),
    Category("privacy_requests", "legal.PrivacyRequest", ANONYMISE, blank={"details": "", "ip_address": None}),
    # --- money: the law requires these; the user row they point at is anonymised
    Category("orders", "payments.Order", KEEP, note="tax and accounting records"),
    Category("subscriptions", "core.UserSubscription", ANONYMISE, blank={"notes": ""}),
    Category("referral_code", "payments.ReferralCode", DELETE),
    Category("referrals", "payments.Referral", ANONYMISE, fk=("referrer", "referee"), blank={"note": ""}),
    Category("student_verifications", "payments.StudentVerification", DELETE),
    Category("promotion_redemptions", "payments.PromotionRedemption", KEEP, note="finance"),
    Category("coupon_redemptions", "payments.CouponRedemption", KEEP, note="finance"),
    Category("coupon_assignments", "payments.CouponAssignment", DELETE),
    Category("saved_payment_methods", "payments.PaymentMethodToken", DELETE, note="gateway token only; no card data"),
)

# Models with a user link that are not personal data about the user (they record what STAFF did, or are shared
# configuration). Every other user-linked model must be in CATEGORIES (checked by a test).
NOT_PERSONAL: dict[str, str] = {
    "accounts.StaffSecurityKey": "staff security keys; staff accounts are not erased through this flow",
    "accounts.BreakGlassCode": "staff emergency sign-in codes; staff accounts are not erased through this flow",
    "ads.AdCreative": "created_by and approved_by: staff only (SET_NULL); no visitor or job seeker is stored",
    "ads.AdPlacement": "updated_by: staff only (SET_NULL)",
    "analytics.ReportRun": "created_by: staff report runs",
    "analytics.SegmentSnapshot": "counts only; created_by: staff",
    "core.AdminJob": "requested_by: staff background jobs",
    "intelligence.AIEvalCase": "created_by: staff evaluation prompts",
    "intelligence.AIEvalRun": "started_by: staff evaluation runs",
    "intelligence.AIRedactionPolicy": "updated_by: staff",
    "intelligence.AdminChatMessage": "staff admin assistant history; expires by ADMIN_CHAT_RETENTION_DAYS",
    "monitoring.MaintenanceWindow": "created_by: staff",
    "payments.Dispute": "finance, kept; user row is anonymised",
    "core.Media": "uploaded_by: staff uploads, SET_NULL",
    "core.PlatformConfig": "updated_by: staff",
    "core.FeatureOverride": "updated_by: staff",
    "core.AdminRoleAssignment": "staff roles; staff accounts are not erased through this flow",
    "core.CustomRole": "created_by: staff",
    "core.ApprovalRequest": "staff workflow",
    "core.AdminNotification": "staff",
    "core.ExportJob": "staff export audit",
    "core.AuditEvent": "audit log, kept for security; actor link only",
    "core.CmsBlock": "created_by: staff",
    "core.CmsVersion": "staff",
    "analytics.Segment": "staff",
    "emails.EmailProviderConfig": "updated_by: staff sending settings",
    "emails.EmailContact": "created_by: staff; created_by: staff; the contact row itself is deleted by email in gdpr_data._erase_email_center",
    "emails.CenterTemplate": "created_by / approved_by: staff",
    "emails.CenterCampaign": "created_by: staff",
    "analytics.WinbackDraft": "staff",
    "analytics.SavedReport": "staff saved reports (admin 'saved views')",
    "rashid.KnowledgeDocument": "staff",
    "rashid.KnowledgeDocumentVersion": "staff",
    "rashid.RashidRule": "staff",
    "rashid.RashidReactionRule": "staff",
    "verification.VerificationResult": "override_by: staff",
    "verification.BlockedDomain": "staff",
    "verification.ApprovedATS": "staff",
    "intelligence.PromptVersion": "staff",
    "intelligence.AIGatewayConfig": "staff",
    "intelligence.AIProviderCredential": "staff",
    "payments.LedgerAccount": "owner_user: finance ledger, kept; user row is anonymised",
    "payments.PlanPrice": "staff",
    "payments.PricingSetting": "staff",
    "payments.PlanChange": "staff-authored plan changes; created_by is a staff admin",
    "payments.Grant": "granted_by: staff",
    "payments.RefundRequest": "finance, kept; user row is anonymised",
    "payments.AdjustmentRequest": "finance, kept; user row is anonymised",
    "payments.FinancialAuditLog": "finance audit, kept",
    "legal.PolicyVersion": "staff",
    "legal.PrivacyRequestEvent": "actor: staff audit of the request",
    "legal.LegalHold": "legal hold records are kept; they block erasure",
    "legal.IncidentReport": "staff",
    "legal.LegalEntityConfig": "staff",
    "outreach.OutreachCampaign": "staff",
    "accounts.DataExportRequest": "the request itself; its file is removed by the retention task",
    "accounts.AccountDeletionRequest": "the erasure ticket itself",
    "assessment.Assessment": "created_by: staff who authored the assessment, not a candidate record",
    "core.Redirect": "created_by: staff",                                          # P01
    "core.SavedView": "owner: staff console saved views",                          # P01
    "core.StaffPermissionDeny": "staff permission rules",                          # P01
    "core.StaffUiPreference": "staff console preferences",                         # P01
    "monitoring.Incident": "acknowledged_by, resolved_by, reviewed_by: staff",     # P10
    "monitoring.IncidentEntry": "author: staff",                                   # P10
    "monitoring.RestoreDrill": "recorded_by: staff",                               # P10
    "notifications.CampaignSend": "created_by: staff",                             # P10
    "notifications.CampaignTemplate": "created_by: staff",                         # P10
    "verification.ApplyLinkSetting": "updated_by: staff",                          # P04
}


class ErasureError(Exception):
    """One or more categories could not be erased; the account row is left untouched so the task can be re-run."""


class LegalHoldError(ErasureError):
    """The user is under an active legal hold: nothing was erased."""


def _model(label: str):
    try:
        return apps.get_model(label)
    except LookupError:
        return None


def _rows(cat: Category, model, user):
    q = models.Q()
    for name in cat.fk:
        q |= models.Q(**{name: user})
    return model._default_manager.filter(q)


def _file_fields(model) -> list[str]:
    return [f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField)]


def _delete_files(row, model) -> None:
    for name in _file_fields(model):
        fieldfile = getattr(row, name, None)
        if fieldfile:
            try:
                fieldfile.delete(save=False)
            except Exception:  # a missing file must not block erasure
                logger.warning("gdpr: could not delete file %s.%s", model._meta.label, name, exc_info=True)


def _export_value(value: Any) -> Any:
    if isinstance(value, models.fields.files.FieldFile):
        return value.name or ""
    return value


def _row_dict(row, cat: Category) -> dict:
    out: dict[str, Any] = {}
    for f in row._meta.concrete_fields:
        if f.primary_key or f.name in cat.exclude_export:
            continue
        if f.is_relation:
            related = getattr(row, f.name, None)
            if f.related_model is not None and f.related_model._meta.label == "accounts.User":
                continue  # the owner (or another person): never export user identities here
            out[f.name] = str(related) if related is not None else None
            continue
        out[f.name] = _export_value(getattr(row, f.name))
    for export_key, manager in cat.children:
        out[export_key] = [_row_dict(child, Category(export_key, "", KEEP)) for child in getattr(row, manager).all()]
    return out


def _contact_rows(email: str):
    from apps.core.contact import contact_messages_for

    return contact_messages_for(email)


def collect_user_data(user) -> dict:
    """Everything stored about ``user``, only theirs, for the data export. JSON-safe."""
    data: dict[str, Any] = {
        "account": {
            "email": user.email, "first_name": user.first_name, "last_name": user.last_name, "role": user.role,
            "date_joined": user.date_joined, "last_login": user.last_login,
            "avatar": user.avatar.name if getattr(user, "avatar", None) else "",
        },
        "categories": {},
    }
    for cat in CATEGORIES:
        model = _model(cat.model)
        if model is None:
            continue
        data["categories"][cat.key] = [_row_dict(r, cat) for r in _rows(cat, model, user)]
    # Contact form messages sent from the account's e-mail address (matched by sender hash).
    data["categories"]["contact_messages"] = [
        {"received_at": n.first_seen, "text": n.body} for n in _contact_rows(user.email)
    ]
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder, default=str))


def _erase_category(cat: Category, user) -> int:
    model = _model(cat.model)
    if model is None or cat.action == KEEP:
        return 0
    qs = _rows(cat, model, user)
    if cat.action == DELETE:
        n = 0
        for row in qs:
            _delete_files(row, model)
            row.delete()
            n += 1
        return n
    # anonymise
    files = [f for f in _file_fields(model) if f in cat.blank]
    for row in qs:
        for name in files:
            fieldfile = getattr(row, name, None)
            if fieldfile:
                try:
                    fieldfile.delete(save=False)
                except Exception:
                    logger.warning("gdpr: could not delete file %s.%s", cat.model, name, exc_info=True)
    return qs.update(**cat.blank)


def _erase_export_files(user) -> int:
    """Earlier export files hold the user's data: remove the files and the request rows."""
    from django.core.files.storage import default_storage

    from apps.accounts.models_gdpr import DataExportRequest

    n = 0
    for req in DataExportRequest.objects.filter(user=user):
        if req.file_path:
            try:
                default_storage.delete(req.file_path)
            except Exception:
                logger.warning("gdpr: could not delete export file %s", req.file_path, exc_info=True)
        req.delete()
        n += 1
    return n


def _erase_contact_messages(email: str) -> int:
    """Delete the contact form messages sent from this address. An address already anonymised matches nothing."""
    if not email or email.endswith("@anonymized.local"):
        return 0
    n, _ = _contact_rows(email).delete()
    return n


def _erase_event_targets(user) -> int:
    """Event rows written by anyone whose target is this user (for example first_login, profile_completed):
    the target id is the user's primary key, so it is blanked. The event_log category above only covers
    rows where the user is the actor."""
    from apps.career.models import CareerProfile
    from apps.events.models import EventLog

    ids = {str(user.pk)}
    if getattr(user, "uuid", None):
        ids.add(str(user.uuid))
    # profile events (profiles/views.py) point at the user's career profile uuid with target_type "user"
    ids.update(str(u) for u in CareerProfile.objects.filter(user=user).values_list("uuid", flat=True))
    # exact values (writers use "user" and the Django admin "User"), so the (target_type, target_id) index is used
    rows = EventLog.objects.filter(target_type__in=("user", "User"), target_id__in=ids)
    # no recorded actor: the request context (address, browser, session) is most likely the erased person's own
    n = rows.filter(user__isnull=True).update(target_id="", data={}, ip_address=None, user_agent="", session_id="")
    # written by another signed-in account: that account keeps its own context
    return n + rows.update(target_id="", data={})


def _erase_email_center(email: str) -> dict[str, int]:
    """Email Center rows that hold the account address (case-insensitive), whether or not they link to the user.

    * EmailContact: deleted (the marketing address itself).
    * CenterRecipient / CenterInvitation: kept as counters for campaigns, address and name removed.
    * ContactImportBatch: the address is removed from the stored rows and error values.
    * OutreachSuppression is deliberately NOT touched. It stores the plain address (unique email column, matched
      with iexact by every sender), so it cannot be hashed without breaking the check. Keeping the row is what
      guarantees we never mail this person again; it holds only the address, a reason and a short detail.
      shortcut: plain address on the suppression list; hash it when that list gets a hash column.
    """
    if not email or email.endswith("@anonymized.local"):
        return {"email_center_contacts": 0, "email_center_recipients_by_email": 0, "email_center_invitations_by_email": 0,
                "email_center_import_batches_by_email": 0}
    from apps.emails.models_center import CenterInvitation, CenterRecipient, ContactImportBatch, EmailContact

    n_contacts, _ = EmailContact.objects.filter(email__iexact=email).delete()
    n_recipients = CenterRecipient.objects.filter(email__iexact=email).update(
        user=None, email="removed@anonymized.local", name="", message_id="")
    n_invites = CenterInvitation.objects.filter(email__iexact=email).update(
        accepted_user=None, email="removed@anonymized.local", name="")
    # Import batches keep addresses in JSON (rows: email, name; errors: the value as typed). Batches are purged after
    # 30 days, so this walk is short; it is done in Python because JSON containment differs between databases.
    needle, n_batches = email.strip().lower(), 0
    for batch in ContactImportBatch.objects.all().iterator():
        rows = [r for r in batch.rows if str((r or {}).get("email", "")).strip().lower() != needle]
        errors = [{**e, "value": ""} if needle in str((e or {}).get("value", "")).lower() else e for e in batch.errors]
        if len(rows) != len(batch.rows) or errors != batch.errors:
            batch.rows, batch.errors = rows, errors
            batch.save(update_fields=["rows", "errors"])
            n_batches += 1
    return {"email_center_contacts": n_contacts, "email_center_recipients_by_email": n_recipients,
            "email_center_invitations_by_email": n_invites, "email_center_import_batches_by_email": n_batches}


def _anonymise_user(user) -> None:
    if getattr(user, "avatar", None):
        try:
            user.avatar.delete(save=False)
        except Exception:
            logger.warning("gdpr: could not delete avatar", exc_info=True)
    user.email = ANON_EMAIL.format(id=user.id)
    user.first_name = ""
    user.last_name = ""
    user.is_active = False
    user.set_unusable_password()
    if hasattr(user, "is_deleted"):
        user.is_deleted = True
        user.deleted_at = timezone.now()
    user.save()
    outstanding = _model("token_blacklist.OutstandingToken")
    if outstanding is not None:
        outstanding.objects.filter(user=user).delete()


def erase_user_data(user, *, anonymise_user: bool = True) -> dict[str, int]:
    """Delete or anonymise the user's personal data in every registered place. Idempotent.

    Each category runs in its own savepoint. If any fails, nothing about the account row changes and
    ErasureError names the failed categories, so the caller can mark the request failed and retry.
    A user under an active legal hold is refused up front (LegalHoldError, nothing erased) for every caller.
    """
    from apps.legal.models import LegalHold

    if LegalHold.objects.filter(user=user, released_at__isnull=True).exists():
        raise LegalHoldError("account is under an active legal hold")
    results: dict[str, int] = {}
    errors: list[str] = []
    account_email = user.email  # read before the account row is anonymised
    try:
        with transaction.atomic():
            results["contact_messages"] = _erase_contact_messages(account_email)
    except Exception as exc:
        logger.error("gdpr: erasing contact messages failed: %s", exc, exc_info=True)
        errors.append(f"contact_messages: {exc}")
    try:
        with transaction.atomic():
            results.update(_erase_email_center(account_email))
    except Exception as exc:
        logger.error("gdpr: erasing email center rows failed: %s", exc, exc_info=True)
        errors.append(f"email_center: {exc}")
    try:
        with transaction.atomic():
            results["event_targets"] = _erase_event_targets(user)
    except Exception as exc:
        logger.error("gdpr: erasing event targets failed: %s", exc, exc_info=True)
        errors.append(f"event_targets: {exc}")
    try:
        with transaction.atomic():
            results["data_export_files"] = _erase_export_files(user)
    except Exception as exc:
        logger.error("gdpr: erasing export files failed: %s", exc, exc_info=True)
        errors.append(f"data_export_files: {exc}")
    for cat in CATEGORIES:
        try:
            with transaction.atomic():
                results[cat.key] = _erase_category(cat, user)
        except Exception as exc:
            logger.error("gdpr: erasing %s failed: %s", cat.key, exc, exc_info=True)
            errors.append(f"{cat.key}: {exc}")
    if errors:
        raise ErasureError("; ".join(errors))
    if anonymise_user:
        _anonymise_user(user)
    return results
