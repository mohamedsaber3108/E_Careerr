"""
Data dictionary (spec 08 task 4): one definition for every metric the analytics
console shows. The dashboards in dashboards.py must return exactly these keys;
a test enforces it, so a metric cannot ship without a definition.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Metric:
    key: str
    dashboard: str  # candidate | company | scraping | revenue
    label_en: str
    label_ar: str
    definition_en: str
    definition_ar: str
    source: str  # table or event the number is computed from
    unit: str = ""  # six numbers only: per10 | pct | usd


def _m(key, dashboard, label_en, label_ar, definition_en, definition_ar, source):
    return Metric(key, dashboard, label_en, label_ar, definition_en, definition_ar, source)


METRICS: tuple[Metric, ...] = (
    _m("signups", "candidate", "New candidates", "مرشحون جدد",
       "Candidate accounts created in the period (not deleted).",
       "حسابات المرشحين المنشأة في الفترة (غير المحذوفة).", "accounts_user.created_at"),
    _m("active_candidates", "candidate", "Active candidates", "مرشحون نشطون",
       "Candidates who signed in during the period.",
       "المرشحون الذين سجلوا الدخول خلال الفترة.", "accounts_user.last_login"),
    _m("job_views", "candidate", "Job views", "مشاهدات الوظائف",
       "job_viewed events recorded by the server in the period (browser copies are not counted).",
       "أحداث job_viewed المسجلة من الخادم في الفترة (نسخ المتصفح غير محسوبة).", "events_log.job_viewed"),
    _m("apply_clicks", "candidate", "Apply clicks", "نقرات التقديم",
       "job_applied events from the apply click (data.source = job_apply_view), recorded by the server.",
       "أحداث job_applied الناتجة عن نقرة التقديم (من الخادم).", "events_log.job_applied"),
    _m("first_logins", "candidate", "First sign-ins", "أول تسجيل دخول",
       "first_login events: an account's first sign-in (server side).",
       "أحداث first_login: أول تسجيل دخول للحساب (من الخادم).", "events_log.first_login"),
    _m("cvs_parsed", "candidate", "CVs parsed", "سير ذاتية تم تحليلها",
       "cv_parsed events in the period.", "أحداث cv_parsed في الفترة.", "events_log.cv_parsed"),
    _m("profiles_completed", "candidate", "Profiles completed", "ملفات مكتملة",
       "profile_completed events: the profile score first reached 80 percent.",
       "أحداث profile_completed: وصل اكتمال الملف إلى ٨٠٪ لأول مرة.", "events_log.profile_completed"),
    _m("job_saves", "candidate", "Job saves", "حفظ الوظائف",
       "job_saved events in the period.", "أحداث job_saved في الفترة.", "events_log.job_saved"),
    _m("apply_confirmed", "candidate", "Applications confirmed", "تقديمات مؤكدة",
       "job_applied events from a submitted application (data.source = submit_application).",
       "أحداث job_applied الناتجة عن تقديم مكتمل.", "events_log.job_applied"),
    _m("cover_letters", "candidate", "Cover letters generated", "خطابات تقديم مولدة",
       "cover_letter_generated events in the period.", "أحداث cover_letter_generated في الفترة.",
       "events_log.cover_letter_generated"),
    _m("cv_tailors", "candidate", "CV tailoring runs", "تخصيص السيرة الذاتية",
       "cv_tailored events from the server in the period.", "أحداث cv_tailored من الخادم في الفترة.",
       "events_log.cv_tailored"),
    _m("interviews_started", "candidate", "Interviews started", "مقابلات بدأت",
       "interview_session_started events in the period.", "أحداث interview_session_started في الفترة.",
       "events_log.interview_session_started"),
    _m("interviews_completed", "candidate", "Interviews completed", "مقابلات اكتملت",
       "interview_session_completed events in the period.", "أحداث interview_session_completed في الفترة.",
       "events_log.interview_session_completed"),
    _m("rashid_messages", "candidate", "Rashid messages", "رسائل رشيد",
       "ai_message_sent events (chat over REST or socket) in the period.",
       "أحداث ai_message_sent (عبر الواجهة أو المقبس) في الفترة.", "events_log.ai_message_sent"),
    _m("upgrade_prompts", "candidate", "Upgrade prompts shown", "طلبات الترقية المعروضة",
       "upgrade_prompt_shown events: a plan refusal answered to the user.",
       "أحداث upgrade_prompt_shown: رفض بسبب الباقة.", "events_log.upgrade_prompt_shown"),
    _m("checkouts_started", "candidate", "Checkouts started", "بدء الدفع",
       "checkout_started events (an order was created).", "أحداث checkout_started (إنشاء طلب).",
       "events_log.checkout_started"),
    _m("cv_uploads", "candidate", "CV uploads", "رفع السير الذاتية",
       "cv_uploaded events in the period.", "أحداث cv_uploaded في الفترة.", "events_log.cv_uploaded"),
    _m("view_to_apply_rate", "candidate", "View to apply rate", "نسبة المشاهدة إلى التقديم",
       "apply_clicks divided by job_views, as a percentage. Empty when there are no views.",
       "نقرات التقديم مقسومة على المشاهدات كنسبة مئوية. فارغة عند عدم وجود مشاهدات.", "derived"),
    _m("companies_total", "company", "Companies", "الشركات",
       "Active company records.", "سجلات الشركات الفعالة.", "jobs_company.is_active"),
    _m("companies_verified", "company", "Verified companies", "شركات موثقة",
       "Active companies with is_verified set.", "الشركات الفعالة التي تم توثيقها.", "jobs_company.is_verified"),
    _m("employer_accounts", "company", "Employer accounts", "حسابات أصحاب العمل",
       "Users with the employer role, not deleted.", "المستخدمون بدور صاحب عمل وغير المحذوفين.", "accounts_user.role"),
    _m("active_subscriptions", "company", "Company subscriptions", "اشتراكات الشركات",
       "Company subscriptions with status active or trial.", "اشتراكات الشركات بحالة فعالة أو تجريبية.",
       "core_company_subscription.status"),
    _m("active_jobs", "company", "Active jobs", "الوظائف الفعالة",
       "Jobs whose quality state is active, probably active or direct verified.",
       "وظائف حالتها فعالة أو غالبا فعالة أو موثقة مباشرة.", "jobs_job.quality_state"),
    _m("scraper_runs", "scraping", "Scraper runs", "تشغيلات الجمع",
       "Scraper runs started in the period.", "تشغيلات الجمع التي بدأت في الفترة.", "scraper_run.started_at"),
    _m("jobs_fetched", "scraping", "Jobs fetched", "وظائف تم جلبها",
       "Sum of fetched across runs in the period.", "مجموع المجلوب عبر التشغيلات في الفترة.", "scraper_run.fetched"),
    _m("direct_apply_verified", "scraping", "Verified direct-apply jobs", "وظائف تقديم مباشر موثقة",
       "Sum of direct_apply_verified across runs in the period.",
       "مجموع direct_apply_verified عبر التشغيلات في الفترة.", "scraper_run.direct_apply_verified"),
    _m("run_error_rate", "scraping", "Run error rate", "نسبة أخطاء التشغيل",
       "Sum of errors divided by sum of fetched, as a percentage.",
       "مجموع الأخطاء مقسوما على المجلوب كنسبة مئوية.", "scraper_run.errors"),
    _m("degraded_runs", "scraping", "Degraded runs", "تشغيلات متدهورة",
       "Runs flagged degraded in the period.", "التشغيلات المعلمة كمتدهورة في الفترة.", "scraper_run.degraded"),
    _m("paid_orders", "revenue", "Paid orders", "طلبات مدفوعة",
       "Orders with status paid created in the period.", "الطلبات المدفوعة المنشأة في الفترة.", "payments_order.status"),
    _m("revenue_minor", "revenue", "Revenue (minor units)", "الإيرادات (أصغر وحدة)",
       "Sum of succeeded payment amounts in the period, per currency, in minor units.",
       "مجموع مبالغ الدفعات الناجحة في الفترة لكل عملة بأصغر وحدة.", "payments_payment.amount"),
    _m("failed_payments", "revenue", "Failed payments", "دفعات فاشلة",
       "Payments with status failed in the period.", "الدفعات الفاشلة في الفترة.", "payments_payment.status"),
    _m("refunds", "revenue", "Refunded orders", "طلبات مستردة",
       "Orders with status refunded updated in the period.", "الطلبات المستردة المحدثة في الفترة.", "payments_order.status"),
)

# The six numbers of the admin home (six_numbers.py). Apart from METRICS: they have a sample floor and a fixed window.
SIX: tuple[Metric, ...] = (
    Metric("interviews_per_10", "home", "Interviews per 10 applications", "مقابلات لكل ١٠ تقديمات",
           "Of the applications candidates marked as sent, how many reached an interview or an offer, per 10.",
           "من التقديمات التي أكد المرشح إرسالها، كم وصل إلى مقابلة أو عرض، لكل ١٠.", "jobs_trackercard", "per10"),
    Metric("active_who_open_a_job", "home", "Active candidates who open a job", "مرشحون نشطون فتحوا وظيفة",
           "Signed-in candidates with any server event who also opened a job page. Visitors without an account are not counted.",
           "المرشحون المسجلون الذين لهم نشاط وفتحوا صفحة وظيفة. الزائر بلا حساب غير محسوب.", "events_log", "pct"),
    Metric("signup_to_first_kit", "home", "Sign-up to first tailored CV or letter", "من التسجيل إلى أول سيرة أو خطاب",
           "New candidates who made a tailored CV or a cover letter within 7 days of joining.",
           "المرشحون الجدد الذين جهزوا سيرة مخصصة أو خطاب تقديم خلال ٧ أيام من التسجيل.", "events_log", "pct"),
    Metric("applications_answered", "home", "Applications answered", "تقديمات تم الرد عليها",
           "Applications sent on our site that the company shortlisted or rejected. Viewed is not an answer.",
           "التقديمات المرسلة على موقعنا التي قبلتها الشركة مبدئيا أو رفضتها. المشاهدة ليست ردا.",
           "employers_jobapplication", "pct"),
    Metric("paid_conversion", "home", "Active candidates who paid", "مرشحون نشطون دفعوا",
           "Candidates with a paid order in the period, out of candidates who signed in during it.",
           "المرشحون الذين لهم طلب مدفوع في الفترة من بين من سجلوا الدخول خلالها.", "payments_order", "pct"),
    Metric("ai_cost_per_active", "home", "AI cost per active candidate", "تكلفة الذكاء لكل مرشح نشط",
           "AI cost of candidates in US dollars, divided by candidates who signed in during the period.",
           "تكلفة الذكاء الاصطناعي للمرشحين بالدولار مقسومة على من سجلوا الدخول خلال الفترة.",
           "intelligence_ai_usage", "usd"),
)

BY_KEY = {m.key: m for m in METRICS}
DASHBOARDS = ("candidate", "company", "scraping", "revenue")


def as_rows() -> list[dict]:
    return [
        {"key": m.key, "dashboard": m.dashboard, "label_en": m.label_en, "label_ar": m.label_ar,
         "definition_en": m.definition_en, "definition_ar": m.definition_ar, "source": m.source}
        for m in METRICS
    ]
