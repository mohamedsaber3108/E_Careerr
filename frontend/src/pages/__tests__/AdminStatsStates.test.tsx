/**
 * CAR-ADM-01: a failed admin stats query never shows 0. The overview shows
 * "—" for every number, "Not available" in the charts, and an error line
 * with Retry (EN and AR).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AdminDashboard from "../AdminDashboard";

const mocks = vi.hoisted(() => ({
  reload: vi.fn(),
  state: { error: "boom" as string | null, lang: "en" as "en" | "ar", verified: true },
}));

vi.mock("@/hooks/use-admin-stats", () => ({
  useAdminStats: () => ({
    stats: mocks.state.error ? null : { total_jobs: 12, pending_review: 1, active_sources: 2, total_saves: 3, total_clicks: 4, total_views: 5, total_users: 6, jobs_this_week: 7, ...(mocks.state.verified ? { listed_jobs: 8713, listed_verified_apply: 108 } : {}) },
    charts: { jobs_by_industry: [], jobs_by_source: [] },
    isLoading: false,
    error: mocks.state.error,
    reload: mocks.reload,
  }),
  fetchActivityLogs: vi.fn().mockResolvedValue([]),
}));
vi.mock("@/hooks/use-feature-flags", () => ({
  useFeatureFlags: () => ({ flags: [], isLoading: false, toggleFlag: vi.fn(), isEnabled: () => false, reload: vi.fn() }),
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.state.lang, dir: mocks.state.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));
vi.mock("@/components/admin/AdminAlertsBanner", () => ({ AdminAlertsBanner: () => null }));
vi.mock("@/services/client", () => ({ apiRequest: vi.fn().mockResolvedValue({}) }));

function renderOverview() {
  return render(
    <MemoryRouter initialEntries={["/admin"]}>
      <AdminDashboard />
    </MemoryRouter>,
  );
}

describe("Admin overview numbers (CAR-ADM-01)", () => {
  beforeEach(() => {
    mocks.reload.mockClear();
    mocks.state.error = "boom";
    mocks.state.lang = "en";
    mocks.state.verified = true;
  });

  it("shows — and an error line, never 0, when the stats query fails", () => {
    renderOverview();
    expect(screen.getByRole("alert").textContent).toMatch(/could not load the numbers/i);
    for (const label of ["Total Jobs", "Pending Review", "Total Users", "Job Views", "Verified Apply URL"]) {
      const card = screen.getByText(label).parentElement as HTMLElement;
      expect(card.textContent).toContain("—");
      expect(card.textContent).not.toMatch(/(^|[^0-9])0([^0-9]|$)/);
    }
    expect(screen.queryByText(/\+0 this week/)).toBeNull();
  });

  it("charts say Not available, not No data yet, when the query fails", () => {
    renderOverview();
    expect(screen.getAllByText("Not available (load failed)").length).toBeGreaterThan(0);
    expect(screen.queryByText("No data yet")).toBeNull();
    expect(screen.queryByText("No activity logged yet")).toBeNull();
  });

  it("Retry reloads the numbers", () => {
    renderOverview();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(mocks.reload).toHaveBeenCalledTimes(1);
  });

  it("Arabic: the error line and Retry are in Arabic", () => {
    mocks.state.lang = "ar";
    renderOverview();
    expect(screen.getByRole("alert").textContent).toContain("تعذّر تحميل الأرقام");
    expect(screen.getByRole("button", { name: "إعادة المحاولة" })).toBeInTheDocument();
  });

  it("shows the real numbers and no error line when the query works", () => {
    mocks.state.error = null;
    renderOverview();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText("12")).toBeInTheDocument();
    expect(screen.getByText("+7 this week")).toBeInTheDocument();
  });

  it("O19-8.2 audit: shows verified apply URLs out of listed jobs", () => {
    mocks.state.error = null;
    renderOverview();
    const card = screen.getByText("Verified Apply URL").parentElement as HTMLElement;
    expect(card.textContent).toContain("108 / 8713");
    expect(screen.getByText("1.2% of listed jobs")).toBeInTheDocument();
  });

  it("O19-8.2 audit: an older API without the fields shows —, never 0", () => {
    mocks.state.error = null;
    mocks.state.verified = false;
    renderOverview();
    const card = screen.getByText("Verified Apply URL").parentElement as HTMLElement;
    expect(card.textContent).toContain("—");
    expect(screen.queryByText(/of listed jobs/)).toBeNull();
  });
});
