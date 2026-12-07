"""Arabic names for admin models, by model label (app_label.ModelName). English comes from verbose_name_plural."""

MODEL_LABELS_AR: dict[str, str] = {
    "accounts.User": "المستخدمون",
    "jobs.Job": "الوظائف",
    "jobs.Company": "الشركات",
    "jobs.Source": "مصادر الوظائف",
    "verification.BlockedDomain": "المواقع المحظورة",
    "core.FeatureFlag": "مفاتيح الميزات",
    "core.AuditEvent": "سجل التدقيق",
    "core.ApprovalRequest": "طلبات الموافقة",
    "payments.Payment": "المدفوعات",
    "payments.Plan": "الخطط والأسعار",
    "intelligence.AIProviderCredential": "مفتاح نموذج الذكاء الاصطناعي",
    "monitoring.Incident": "الحوادث",
}
