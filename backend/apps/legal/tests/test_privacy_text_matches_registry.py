"""The public privacy texts must describe the data stores the erasure registry really covers (AUDIT 12.14).

The English and Arabic seed texts are checked against `apps.accounts.gdpr_data.CATEGORIES`, the retention
constants and the integrations in code. A new data category with no mention in the texts fails here, so the
privacy page cannot silently fall behind the platform.
"""
import re

import pytest

from apps.accounts import gdpr_data, retention
from apps.legal.management.commands import seed_legal as sl

def norm(text: str) -> str:
    """One line per text: the seed wraps long lines, so compare without line breaks."""
    return re.sub(r"\s+", " ", text)


PRIVACY, RIGHTS, SUB = norm(sl.PRIVACY_MD), norm(sl.DATA_RIGHTS_MD), norm(sl.SUBPROCESSORS_MD)
PAYSEC, AIDISC = norm(sl.PAYMENT_SECURITY_MD), norm(sl.AI_DISCLOSURE_MD)
EN = " ".join([PRIVACY, RIGHTS, SUB, AIDISC, PAYSEC]).lower()
AR = norm(" ".join(sl.AR_TRANSLATIONS[k] for k in ("privacy", "data-rights", "subprocessors", "ai-disclosure", "payment-security")))

# registry category key -> words of the English text that cover it (any one is enough)
COVERED_BY = {
    "user_profile": ["profile"], "career_profile": ["profile"], "career_skills": ["profile"], "career_learning": ["profile"],
    "talent_score": ["profile"], "career_brain": ["profile"], "career_goals": ["profile"], "onboarding_progress": ["profile"],
    "career_interview_sessions": ["interview practice"], "interview_sessions": ["interview practice"],
    "resumes": ["cv files", "cv data"], "resume_profile_sections": ["cv files", "cv data"],
    "skill_verifications": ["profile"], "assessment_attempts": ["profile"], "skill_badges": ["profile"],
    "salary_benchmarks": ["profile"], "salary_insights": ["profile"], "salary_alerts": ["profile"],
    "github_connection": ["github"], "portfolio_analyses": ["github"],
    "cover_letters": ["cover letters"], "job_applications": ["application data", "job applications"],
    "apply_clicks": ["apply clicks"], "tracker_cards": ["application board", "reminder date"], "saved_jobs": ["saved jobs"], "job_alerts": ["job alerts"],
    "job_match_scores": ["job match scores"], "recommendation_feedback": ["saved items", "job match scores"],
    "rashid_profile": ["rasheed"], "rashid_conversations": ["rasheed"], "rashid_memory": ["rasheed"],
    "rashid_story_bank": ["rasheed"], "rashid_usage": ["rasheed"],
    # spec 11: Rashid's display choices and the log of reactions shown (event name only) are usage data about Rashid
    "rashid_reaction_prefs": ["rasheed"], "rashid_reaction_log": ["rasheed", "usage/event data"],
    "notifications": ["notifications"], "user_notifications": ["notifications"], "notification_preferences": ["notifications"],
    "email_log": ["log of the emails"], "event_log": ["usage/event data"], "activity_log": ["usage/event data"],
    "ai_usage": ["usage/event data"], "ai_cost_daily": ["usage/event data"], "ai_batch_jobs": ["usage/event data"], "ai_semantic_cache": ["usage/event data"], "ai_semantic_cache_hits": ["usage/event data"], "prompt_usage": ["usage/event data"],
    "employer_profile": ["employer"], "employer_team_membership": ["employer"], "candidate_rankings": ["employer"],
    "talent_discoveries": ["employer"], "talent_pool_entries": ["talent pool"], "company_claims": ["employer", "account data"],
    "extension_tokens": ["browser extension tokens"], "staff_mfa": ["account data"], "email_addresses": ["account data"],
    "social_accounts": ["account data"], "admin_notes_about_user": ["account data"], "winback_targets": ["usage/event data"],
    "policy_acceptances": ["consent"], "consent_records": ["consent"], "cookie_consents": ["consent", "cookie"],
    "marketing_preferences": ["marketing"], "privacy_requests": ["data request", "privacy center"],
    "orders": ["order/payment records", "orders and invoices"], "subscriptions": ["order/payment records", "orders and invoices"],
    "referral_code": ["account data"], "referrals": ["account data"], "student_verifications": ["account data"],
    "promotion_redemptions": ["orders and invoices"], "coupon_redemptions": ["orders and invoices"], "coupon_assignments": ["orders and invoices"], "saved_payment_methods": ["orders and invoices"],
    # P10 categories (added to the registry when P10 merges), each mapped by its own wording.
    "daily_picks": ["daily job picks"], "monthly_report": ["profile"],  # FT-18: built from the profile, skills, talent score and application board
    "daily_plan": ["daily job picks"],  # the plan is today's picks plus the CV to send; owner to confirm the wording
    "campaign_deliveries": ["campaign and win-back emails"],
    "email_center_recipients": ["campaign and win-back emails"], "email_center_invitations": ["campaign and win-back emails"],
    "email_center_import_batches": ["campaign and win-back emails"],
    "problem_reports": ["report a problem"],
}


def test_every_registry_category_is_covered_by_the_texts():
    unmapped = sorted({c.key for c in gdpr_data.CATEGORIES} - set(COVERED_BY))
    assert not unmapped, f"Say where the privacy text covers these new categories, then add them to COVERED_BY: {unmapped}"
    missing = sorted(k for k, words in COVERED_BY.items() if not any(w in EN for w in words))
    assert not missing, f"The privacy texts no longer mention: {missing}"


def test_new_features_are_described_with_their_facts():
    assert "switched off until we enable it" in PRIVACY  # daily picks: flag OFF by default
    assert "only if you gave marketing consent" in PRIVACY and "one-click unsubscribe" in PRIVACY
    assert "user id, the page path" in PRIVACY  # report a problem: user id, page path, text
    for marker in ("الترشيحات اليومية للوظائف", "متوقفة إلى أن", "رسائل الحملات واستعادة النشاط", "إلغاء اشتراك بنقرة واحدة",
                   "الإبلاغ عن مشكلة", "معرّف المستخدم ومسار الصفحة", "لوحة متابعة طلباتك", "تاريخ التذكير"):
        assert marker in AR, marker
    # application board (FT-05): the text names the notes and the reminder date, not only the card
    assert "notes you type" in PRIVACY and "reminder date you set" in PRIVACY


def test_the_extra_stores_are_named():
    for word in ("contact form", "ip address", "user agent", "session identifier", "export files"):
        assert word in EN, word


def test_retention_facts_match_the_code():
    assert str(retention.DEFAULT_APPLY_CLICK_DAYS) in PRIVACY and str(retention.DEFAULT_EVENT_LOG_DAYS) in PRIVACY
    assert str(retention.DEFAULT_CONTACT_DAYS) in PRIVACY and str(retention.DEFAULT_EXPORT_DAYS) in PRIVACY
    assert "This cleanup is always on" in PRIVACY  # contact messages: purged whatever the switch says
    assert "not switched on yet" in PRIVACY  # the rest of the sweep is behind the data_retention switch, OFF by default
    assert "30 days after they are ready" in PRIVACY  # accounts.tasks_gdpr: expires_at = completed + 30 days
    assert "30-day grace" in RIGHTS


def test_sub_processors_match_the_integrations_in_code():
    sub = SUB
    for word in ("Amazon Bedrock", "Amazon Transcribe", "Amazon Polly", "Email provider", "Typesense", "Mastercard Payment Gateway"):
        assert word in sub, word
    # Payments are off and the gateway is MPGS: no text may present Stripe as a live provider.
    for text in (PAYSEC, SUB, sl.AR_TRANSLATIONS["payment-security"], sl.AR_TRANSLATIONS["subprocessors"]):
        assert "Stripe" not in text
    assert "switched off" in PAYSEC
    assert "Polly" in AIDISC and "Transcribe" in AIDISC


@pytest.mark.parametrize("marker", ["رشيد", "Amazon Polly", "Amazon Transcribe", "Amazon Bedrock", "GitHub", "اتصل بنا", "MPGS", "365", "90"])
def test_the_arabic_texts_carry_the_same_facts(marker):
    assert marker in AR, marker


def test_arabic_does_not_claim_stripe_or_a_running_cleanup():
    assert "Stripe" not in AR
    assert "غير مفعّلة بعد" in AR


# ------------------------------------------------------------------ browser extension section (P04 store listing)


@pytest.mark.parametrize("fact", [
    "## Browser extension (E-Career Autofill)",
    "never submits a form",                      # never submits, clicks, answers, uploads
    "only to jobs.usamif.com",                   # the only server it talks to
    "host and path of the employer's",           # what the apply confirmation carries
    "query string and the fragment",             # never sent
    "It never reads what you type",
    "access key, in the extension's local storage only",
    "hash of the key",
    "no data is sold, shared with third parties",
    "Disconnect in the extension popup",
])
def test_privacy_page_states_what_the_extension_reads_sends_and_stores(fact):
    assert fact in PRIVACY, fact


def test_privacy_page_names_the_nine_supported_systems():
    for ats in ("Greenhouse", "Lever", "Ashby", "Workable", "SmartRecruiters", "Teamtailor", "Recruitee", "Workday", "iCIMS"):
        assert ats in PRIVACY, ats


@pytest.mark.parametrize("marker", ["إضافة المتصفح (E-Career Autofill)", "jobs.usamif.com", "boards.greenhouse.io", "لا ترسل نموذجاً",
                                    "لا تُباع أي بيانات", "قطع الاتصال", "iCIMS", "ومسار صفحة"])
def test_arabic_privacy_page_has_the_extension_section(marker):
    assert marker in norm(sl.AR_TRANSLATIONS["privacy"]), marker


def test_extension_section_makes_no_claim_the_store_listing_does_not():
    low = PRIVACY.lower()
    for claim in ("click id", "browsing history is collected", "tracks your browsing"):
        assert claim not in low
    assert "no form content, files, page text or browsing history is sent" in low
