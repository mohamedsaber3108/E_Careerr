import type { AdminModuleDef } from "./moduleRegistry";

/**
 * Tabs moved out of the old pages/AdminDashboard.tsx (spec 01 task 5). Each tab keeps its
 * code unchanged and declares the catalogue permission its backend endpoints already enforce.
 */
export const LEGACY_TAB_MODULES: AdminModuleDef[] = [
  {
    id: "analytics-legacy", labelEn: "Analytics (classic)", labelAr: "التحليلات (العرض القديم)", permission: "reports.view",
    healthPath: "/admin-api/me/", load: () => import("./modules/LegacyAnalyticsModule"),
  },
  {
    id: "csv-import", labelEn: "CSV import", labelAr: "استيراد CSV", permission: "jobs.import",
    healthPath: "/admin-api/me/", load: () => import("./modules/CsvImportModule"),
  },
  {
    id: "media", labelEn: "Media library", labelAr: "مكتبة الوسائط", permission: "content.review",
    healthPath: "/admin-api/media/", load: () => import("./modules/MediaModule"),
  },
  {
    id: "overview", labelEn: "Overview", labelAr: "نظرة عامة", permission: "reports.view",
    healthPath: "/admin-api/me/", load: () => import("./modules/OverviewModule"),
  },
  {
    id: "jobs", labelEn: "Jobs", labelAr: "الوظائف", permission: "jobs.moderate",
    healthPath: "/admin-api/me/", load: () => import("./modules/JobsModule"),
  },
  {
    id: "sources-legacy", labelEn: "Sources (classic)", labelAr: "المصادر (العرض القديم)", permission: "sources.manage",
    healthPath: "/admin-api/me/", load: () => import("./modules/LegacySourcesModule"),
  },
  {
    id: "audit", labelEn: "Audit log", labelAr: "سجل التدقيق", permission: "audit.view",
    healthPath: "/admin-api/audit/", load: () => import("./modules/AuditModule"),
  },
  {
    id: "talent", labelEn: "Talent pools", labelAr: "مجمّعات المواهب", permission: "employers.verify",
    healthPath: "/admin-api/talent-pools/", load: () => import("./modules/TalentModule"),
  },
  {
    id: "companies-legacy", labelEn: "Company directory", labelAr: "دليل الشركات", permission: "employers.verify",
    healthPath: "/admin-api/companies/", load: () => import("./modules/LegacyCompaniesModule"),
  },
  {
    id: "packages-legacy", labelEn: "Plans and subscriptions (classic)", labelAr: "الباقات والاشتراكات (العرض القديم)", permission: "pricing.manage",
    healthPath: "/admin-api/plans/", load: () => import("./modules/LegacyPackagesModule"),
  },
  {
    id: "rashid-usage", labelEn: "Rashid usage", labelAr: "استخدام رشيد", permission: "reports.view",
    healthPath: "/admin-api/rashid/stats/", load: () => import("./modules/LegacyRashidModule"),
  },
  {
    id: "notification-center", labelEn: "User notifications", labelAr: "إشعارات المستخدمين", permission: "reports.view",
    healthPath: "/admin-api/notifications/stats/", load: () => import("./modules/LegacyNotificationCenterModule"),
  },
  {
    id: "settings-hub", labelEn: "Settings", labelAr: "الإعدادات", permission: "system.flags",
    healthPath: "/admin-api/me/", load: () => import("./modules/SettingsHubModule"),
  },
  {
    id: "verification", labelEn: "Verification", labelAr: "التحقق", permission: "jobs.moderate",
    healthPath: "/admin-api/me/", load: () => import("./modules/VerificationModule"),
  },
  {
    id: "matching", labelEn: "Matching", labelAr: "المطابقة", permission: "reports.view",
    healthPath: "/admin-api/me/", load: () => import("./modules/MatchingModule"),
  },
  {
    id: "interviews", labelEn: "Interviews", labelAr: "المقابلات", permission: "reports.view",
    healthPath: "/admin-api/interviews/stats/", load: () => import("./modules/InterviewsModule"),
  },
  {
    id: "ai-center", labelEn: "AI center", labelAr: "مركز الذكاء الاصطناعي", permission: "reports.view",
    healthPath: "/admin-api/ai-costs/", load: () => import("./modules/AiCenterModule"),
  },
  {
    id: "system-health-legacy", labelEn: "System health (classic)", labelAr: "صحة النظام (العرض القديم)", permission: "system.health",
    healthPath: "/admin-api/system-health/", load: () => import("./modules/LegacySystemHealthModule"),
  },
  {
    id: "scraping", labelEn: "Scraping", labelAr: "الجمع", permission: "sources.manage",
    healthPath: "/admin-api/scraper-dashboard/", load: () => import("./modules/ScrapingModule"),
  },
  {
    id: "automations", labelEn: "Automations", labelAr: "الأتمتة", permission: "sources.manage",
    healthPath: "/admin-api/celery-beat/", load: () => import("./modules/AutomationsModule"),
  },
  {
    id: "security", labelEn: "Security and privacy", labelAr: "الأمان والخصوصية", permission: "users.view",
    healthPath: "/admin-api/gdpr/dashboard/", load: () => import("./modules/SecurityModule"),
  },
  {
    id: "search-admin", labelEn: "Search", labelAr: "البحث", permission: "users.view",
    healthPath: "/admin-api/me/", load: () => import("./modules/AdminSearchModule"),
  },
  {
    id: "copilot", labelEn: "Copilot", labelAr: "المساعد الذكي", permission: "admin.copilot",
    healthPath: "/admin-api/me/", load: () => import("./modules/CopilotModule"),
  },
];
