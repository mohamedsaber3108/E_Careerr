import type { AdminModuleDef } from "./moduleRegistry";

/**
 * Tabs moved out of the old pages/AdminDashboard.tsx (spec 01 task 5). Each tab keeps its
 * code unchanged and declares the catalogue permission its backend endpoints already enforce.
 */
export const LEGACY_TAB_MODULES: AdminModuleDef[] = [
  {
    id: "analytics", labelEn: "Analytics", labelAr: "التحليلات", permission: "reports.view",
    healthPath: "/admin-api/me/", load: () => import("./modules/AnalyticsModule"),
  },
  {
    id: "csv-import", labelEn: "CSV import", labelAr: "استيراد CSV", permission: "jobs.import",
    healthPath: "/admin-api/me/", load: () => import("./modules/CsvImportModule"),
  },
  {
    id: "media", labelEn: "Media library", labelAr: "مكتبة الوسائط", permission: "content.review",
    healthPath: "/admin-api/media/", load: () => import("./modules/MediaModule"),
  },
];
