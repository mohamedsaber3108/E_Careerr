import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ lang: "ar" as "en" | "ar" }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/services/client", () => ({
  ApiError: class ApiError extends Error {},
  apiRequest: vi.fn().mockResolvedValue({ results: [], tasks: [], total_sessions: 0 }),
}));
vi.mock("@/lib/admin-api", () => ({
  adminCsvImport: vi.fn(),
  fetchClickAnalytics: vi.fn().mockResolvedValue({ by_job: [], by_source: [] }),
  fetchSearchAnalytics: vi.fn().mockResolvedValue({ total_searches: 3, top_queries: [], zero_result_queries: [] }),
  fetchConversionAnalytics: vi.fn().mockResolvedValue({ total_views: 1, total_clicks: 1, conversion_rate: "100%" }),
}));
vi.mock("@/hooks/use-admin-stats", () => ({
  fetchActivityLogs: vi.fn().mockResolvedValue([]),
  useAdminStats: () => ({ stats: null, charts: null, isLoading: false, error: null, reload: () => {} }),
}));
vi.mock("@/components/admin/AdminJobsTable", () => ({ AdminJobsTable: () => null }));

import AiCenterModule from "../modules/AiCenterModule";
import LegacySystemHealthModule from "../modules/LegacySystemHealthModule";
import ScrapingModule from "../modules/ScrapingModule";
import TalentModule from "../modules/TalentModule";
import VerificationModule from "../modules/VerificationModule";
import MatchingModule from "../modules/MatchingModule";
import InterviewsModule from "../modules/InterviewsModule";
import AutomationsModule from "../modules/AutomationsModule";
import SecurityModule from "../modules/SecurityModule";
import AdminSearchModule from "../modules/AdminSearchModule";
import CopilotModule from "../modules/CopilotModule";
import CsvImportModule from "../modules/CsvImportModule";
import JobsModule from "../modules/JobsModule";
import AnalyticsModule from "../modules/LegacyAnalyticsModule";
import OverviewModule from "../modules/OverviewModule";

const CASES: Array<[string, () => JSX.Element, string, string]> = [
  ["AiCenter", () => <AiCenterModule />, "مركز الذكاء الاصطناعي", "AI Center"],
  ["LegacySystemHealth", () => <LegacySystemHealthModule />, "صحة النظام", "System Health"],
  ["Scraping", () => <ScrapingModule />, "لوحة الجمع", "Scraping Dashboard"],
  ["Talent", () => <TalentModule />, "مجمّعات المواهب", "Talent Pools"],
  ["Verification", () => <VerificationModule />, "مركز التحقق", "Verification Center"],
  ["Matching", () => <MatchingModule />, "تشخيص المطابقة", "Match Diagnostics"],
  ["Interviews", () => <InterviewsModule />, "إدارة المقابلات", "Interview Management"],
  ["Automations", () => <AutomationsModule />, "الأتمتة (Celery Beat)", "Automations (Celery Beat)"],
  ["Security", () => <SecurityModule />, "الأمان والامتثال", "Security & Compliance"],
  ["AdminSearch", () => <AdminSearchModule />, "البحث الشامل", "Global Search"],
  ["Copilot", () => <CopilotModule />, "مساعد الإدارة الذكي", "Admin Copilot"],
  ["CsvImport", () => <CsvImportModule />, "استيراد الوظائف من CSV", "CSV Job Import"],
  ["Analytics", () => <AnalyticsModule />, "إجمالي المشاهدات", "Total Views"],
  ["Overview", () => <QueryClientProvider client={new QueryClient()}><MemoryRouter><OverviewModule /></MemoryRouter></QueryClientProvider>, "الوظائف حسب المصدر", "Jobs by Source"],
];

Element.prototype.scrollIntoView = vi.fn();

describe("legacy tab modules i18n", () => {
  it.each(CASES)("%s renders its Arabic title in ar", async (_n, make, ar) => {
    mocks.lang = "ar";
    render(make());
    expect((await screen.findAllByText(ar)).length).toBeGreaterThan(0);
  });

  it.each(CASES)("%s renders its English title in en", async (_n, make, _ar, en) => {
    mocks.lang = "en";
    render(make());
    expect((await screen.findAllByText(en)).length).toBeGreaterThan(0);
  });

  it("Jobs module search placeholder is Arabic in ar", () => {
    mocks.lang = "ar";
    render(<QueryClientProvider client={new QueryClient()}><JobsModule /></QueryClientProvider>);
    expect(screen.getByPlaceholderText("ابحث في الوظائف...")).toBeInTheDocument();
  });
});
