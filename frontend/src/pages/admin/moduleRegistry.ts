import type { ComponentType } from "react";
import type { AdminMe } from "@/services/adminPlane";
import { LEGACY_TAB_MODULES } from "./legacyTabModules";

/**
 * Admin console module registry (spec 01 task 5, rule 12-admin-frontend).
 * A module is shown only when ALL three hold:
 *  1. its feature switch is on (when the module names one),
 *  2. the signed-in staff user holds its view permission,
 *  3. its backend health probe has not failed.
 * A probe that has not answered yet counts as healthy, so the menu does not flicker.
 */
export type Health = "ok" | "down" | "unknown";

export interface AdminModuleDef {
  id: string;
  labelEn: string;
  labelAr: string;
  /** permission code from apps/core/rbac.py */
  permission: string;
  /** optional global switch key (FeatureFlag.key) */
  flag?: string;
  /** when true the module stays hidden until the flag row exists AND is on (feature defaults OFF) */
  flagOffByDefault?: boolean;
  /** a cheap GET that proves the module's backend answers */
  healthPath?: string;
  /** lazy component for the module body */
  load: () => Promise<{ default: ComponentType }>;
}

export type HiddenReason = "flag_off" | "no_permission" | "unhealthy";

export interface Visibility {
  visible: AdminModuleDef[];
  hidden: { id: string; reason: HiddenReason }[];
}

export function visibleModules(
  defs: AdminModuleDef[],
  me: Pick<AdminMe, "permissions" | "flags"> | null,
  health: Record<string, Health> = {},
): Visibility {
  const visible: AdminModuleDef[] = [];
  const hidden: Visibility["hidden"] = [];
  for (const m of defs) {
    if (!me || !me.permissions.includes(m.permission)) {
      hidden.push({ id: m.id, reason: "no_permission" });
    } else if (m.flag && (m.flagOffByDefault ? me.flags[m.flag] !== true : me.flags[m.flag] === false)) {
      hidden.push({ id: m.id, reason: "flag_off" });
    } else if (health[m.id] === "down") {
      hidden.push({ id: m.id, reason: "unhealthy" });
    } else {
      visible.push(m);
    }
  }
  return { visible, hidden };
}

export const MODULES: AdminModuleDef[] = [
  {
    id: "users", labelEn: "Users", labelAr: "المستخدمون", permission: "users.view",
    healthPath: "/admin-api/users/?page_size=1", load: () => import("./modules/UsersModule"),
  },
  {
    id: "companies", labelEn: "Companies", labelAr: "الشركات", permission: "employers.verify",
    healthPath: "/admin-api/company-verifications/", load: () => import("./modules/CompaniesModule"),
  },
  {
    id: "candidates", labelEn: "Candidates", labelAr: "المرشحون", permission: "candidates.view",
    flag: "candidate_admin", flagOffByDefault: true, healthPath: "/admin-api/candidates/drop-offs/",
    load: () => import("./modules/CandidatesModule"),
  },
  {
    id: "approvals", labelEn: "Approvals", labelAr: "الموافقات", permission: "approvals.decide",
    healthPath: "/admin-api/approvals/?status=pending", load: () => import("./modules/ApprovalsModule"),
  },
  {
    id: "notifications", labelEn: "Alerts", labelAr: "التنبيهات", permission: "system.health",
    healthPath: "/admin-api/notifications/summary/", load: () => import("./modules/NotificationsModule"),
  },
  {
    id: "system-health", labelEn: "System health", labelAr: "صحة النظام", permission: "system.health",
    healthPath: "/admin-api/system-health/summary/", load: () => import("./modules/SystemHealthModule"),
  },
  {
    id: "incidents", labelEn: "Incidents", labelAr: "الحوادث", permission: "system.health",
    flag: "incident_center", flagOffByDefault: true, healthPath: "/admin-api/incidents/",
    load: () => import("./modules/IncidentsModule"),
  },
  {
    id: "security-summaries", labelEn: "Security summaries", labelAr: "ملخصات الأمان", permission: "audit.view",
    flag: "security_console", flagOffByDefault: true, healthPath: "/admin-api/security/summaries/",
    load: () => import("./modules/SecuritySummaryModule"),
  },
  {
    id: "issues", labelEn: "Issues", labelAr: "المشكلات", permission: "system.health",
    flag: "issue_center", flagOffByDefault: true, healthPath: "/admin-api/issues/",
    load: () => import("./modules/IssuesModule"),
  },
  {
    id: "campaigns", labelEn: "Campaigns", labelAr: "الحملات", permission: "notifications.manage",
    flag: "campaigns", flagOffByDefault: true, healthPath: "/admin-api/campaigns/templates/",
    load: () => import("./modules/CampaignsModule"),
  },
  {
    id: "integrations", labelEn: "Integrations", labelAr: "التكاملات", permission: "system.health",
    healthPath: "/admin-api/integrations/", load: () => import("./modules/IntegrationsModule"),
  },
  {
    id: "blocklist", labelEn: "Blocked job sites", labelAr: "مواقع وظائف محظورة", permission: "sources.view",
    healthPath: "/admin-api/blocklist/domains/?page_size=1", load: () => import("./modules/BlocklistModule"),
  },
  {
    id: "switches", labelEn: "Feature switches", labelAr: "مفاتيح الميزات", permission: "system.flags",
    healthPath: "/admin-api/feature-flags/", load: () => import("./modules/SwitchesModule"),
  },
  {
    id: "roles", labelEn: "Staff roles", labelAr: "أدوار الموظفين", permission: "roles.view",
    healthPath: "/admin-api/roles/custom/", load: () => import("./modules/RolesModule"),
  },
  {
    id: "ai", labelEn: "AI Model & API Key", labelAr: "موديل الذكاء الاصطناعي ومفتاح الـAPI", permission: "ai.config",
    healthPath: "/admin-api/ai-config/", load: () => import("./modules/AiConfigModule"),
  },
  {
    id: "rashid-kb", labelEn: "Rashid knowledge", labelAr: "معرفة رشيد", permission: "content.review",
    healthPath: "/rashid/admin/knowledge/", load: () => import("./modules/KnowledgeModule"),
  },
  {
    id: "rashid-rules", labelEn: "Rashid rules", labelAr: "قواعد رشيد", permission: "ai.manage",
    healthPath: "/rashid/admin/rules/", load: () => import("./modules/RashidRulesModule"),
  },
  {
    id: "pricing", labelEn: "Packages & entitlements", labelAr: "الباقات والصلاحيات", permission: "pricing.manage",
    healthPath: "/payments/admin/pricing/features/", load: () => import("./modules/PricingModule"),
  },
  {
    id: "exports", labelEn: "Exports", labelAr: "التصدير", permission: "exports.run",
    healthPath: "/admin-api/exports/", load: () => import("./modules/ExportsModule"),
  },
  {
    id: "analytics", labelEn: "Analytics", labelAr: "التحليلات", permission: "reports.view", flag: "analytics_console",
    healthPath: "/admin-api/analytics/dictionary/", load: () => import("./modules/AnalyticsModule"),
  },
  {
    id: "sources", labelEn: "Scraping sources", labelAr: "مصادر الجمع", permission: "sources.view",
    flag: "scraper_control_center", flagOffByDefault: true, healthPath: "/admin-api/scraping/queue/", load: () => import("./modules/SourcesModule"),
  },
  {
    id: "cms", labelEn: "Content (CMS)", labelAr: "إدارة المحتوى", permission: "content.review",
    flag: "cms_console", flagOffByDefault: true, healthPath: "/admin-api/cms/blocks/", load: () => import("./modules/CmsModule"),
  },
  {
    id: "search-trends", labelEn: "Search trends", labelAr: "اتجاهات البحث", permission: "reports.view",
    flag: "search_trends", flagOffByDefault: true, healthPath: "/admin-api/search-trends/", load: () => import("./modules/SearchTrendsModule"),
  },
  {
    id: "redirects", labelEn: "Redirects", labelAr: "التحويلات", permission: "content.publish",
    flag: "redirects_manager", flagOffByDefault: true, healthPath: "/admin-api/redirects/", load: () => import("./modules/RedirectsModule"),
  },
  {
    id: "direct-apply", labelEn: "Direct apply", labelAr: "التقديم المباشر", permission: "jobs.moderate",
    healthPath: "/admin-api/apply-link-policy/", load: () => import("./modules/DirectApplyModule"),
  },
  ...LEGACY_TAB_MODULES,
];
