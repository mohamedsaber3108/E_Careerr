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
       "job_viewed events in the period. Only events the visitor consented to.",
       "أحداث job_viewed في الفترة، وبموافقة الزائر فقط.", "events_log.job_viewed"),
    _m("apply_clicks", "candidate", "Apply clicks", "نقرات التقديم",
       "apply_clicked events in the period.", "أحداث apply_clicked في الفترة.", "events_log.apply_clicked"),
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

BY_KEY = {m.key: m for m in METRICS}
DASHBOARDS = ("candidate", "company", "scraping", "revenue")


def as_rows() -> list[dict]:
    return [
        {"key": m.key, "dashboard": m.dashboard, "label_en": m.label_en, "label_ar": m.label_ar,
         "definition_en": m.definition_en, "definition_ar": m.definition_ar, "source": m.source}
        for m in METRICS
    ]
