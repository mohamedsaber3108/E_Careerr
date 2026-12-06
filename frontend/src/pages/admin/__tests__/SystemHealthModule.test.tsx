import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({ getSystemHealth: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminPlane", () => ({ getSystemHealth: mocks.getSystemHealth }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SystemHealthModule from "../modules/SystemHealthModule";

const wrap = () =>
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SystemHealthModule />
    </QueryClientProvider>,
  );

const data = {
  overall: "warning",
  checks: [{ name: "Database", status: "healthy", message: "PostgreSQL is responding" }],
  synthetic: {
    enabled: true,
    checks: [{ name: "/health/", passed: false, status_code: 500, latency_ms: 12.4, checked_at: "2026-12-05T10:00:00Z" }],
  },
  alerts: { open_by_severity: { high: 2 }, open_total: 2 },
  error_tracking: { dsn_configured: false },
  security_summary_enabled: true,
};

describe("SystemHealthModule", () => {
  beforeEach(() => {
    mocks.getSystemHealth.mockReset();
    mocks.lang = "en";
  });

  it("shows components, a failing synthetic check and the alert count", async () => {
    mocks.getSystemHealth.mockResolvedValue(data);
    wrap();
    expect(await screen.findByText("PostgreSQL is responding")).toBeInTheDocument();
    expect(screen.getByText("/health/")).toBeInTheDocument();
    expect(screen.getByText("fail")).toBeInTheDocument();
    expect(screen.getByText("not configured")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("renders in Arabic", async () => {
    mocks.lang = "ar";
    mocks.getSystemHealth.mockResolvedValue(data);
    wrap();
    expect(await screen.findByText("صحة النظام")).toBeInTheDocument();
    expect(screen.getByText("فشل")).toBeInTheDocument();
    expect(screen.getByText("غير مُعدّ")).toBeInTheDocument();
  });

  it("shows the permission message on 403", async () => {
    mocks.getSystemHealth.mockRejectedValue(new ApiError("no", 403));
    wrap();
    expect(await screen.findByText("You do not have permission for this page.")).toBeInTheDocument();
  });
});
