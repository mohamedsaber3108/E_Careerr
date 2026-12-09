/** Employer dashboard: open jobs with applicants by stage, new in 7 days, seats, plan usage, new-company states. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import EmployerDashboard from "../EmployerDashboard";

const mocks = vi.hoisted(() => ({
  getEmployerProfile: vi.fn(),
  getEmployerStats: vi.fn(),
  getJobPostings: vi.fn(),
  getEmployerBilling: vi.fn(),
  requestVerification: vi.fn(),
  lang: "en",
}));

vi.mock("@/services/employer", () => ({
  getEmployerProfile: mocks.getEmployerProfile,
  getEmployerStats: mocks.getEmployerStats,
  getJobPostings: mocks.getJobPostings,
  getEmployerBilling: mocks.getEmployerBilling,
  requestVerification: mocks.requestVerification,
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/components/pricing/PlanUsagePanel", () => ({
  PlanUsagePanel: ({ subject }: { subject: string }) => <div data-testid="plan-usage">{subject}</div>,
}));

const PROFILE = {
  id: 1, user_email: "hr@acme.example", user_name: "HR", is_verified: true, verified_at: null,
  verification_requested_at: null, verification_note: "", job_title: "HR", phone: "",
  company: { id: 1, name: "Acme", logo_url: "", website: "", industry: "tech" },
};
const STATS = {
  jobs: { total_jobs: 1, active_jobs: 1, draft_jobs: 0, pending_jobs: 0 },
  applications: { total_applications: 5, new_applications: 2, viewed_applications: 1, shortlisted: 1, rejected: 1, new_last_7_days: 4 },
  engagement: { total_views: 30, total_clicks: 3 },
  is_verified: true,
};
const JOB = {
  id: 9, uuid: "p-9", title: "Backend Engineer", location: "Cairo", remote_type_display: "On-site", status: "published",
  status_display: "Published", applications_count: 5, views_count: 30,
  applications_by_stage: { applied: 2, viewed: 1, shortlisted: 1, rejected: 1 },
};
const BILLING = { usage: { seats_used: 2, seats_limit: 5, seats_remaining: 3, active_jobs: 1, jobs_limit: 3, jobs_remaining: 2 } };

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><EmployerDashboard /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("employer dashboard", () => {
  beforeEach(() => {
    mocks.lang = "en";
    mocks.getEmployerProfile.mockResolvedValue(PROFILE);
    mocks.getEmployerStats.mockResolvedValue(STATS);
    mocks.getJobPostings.mockResolvedValue([JOB]);
    mocks.getEmployerBilling.mockResolvedValue(BILLING);
  });

  it("shows open jobs with applicants by stage, new in 7 days, seats and company plan usage", async () => {
    renderPage();
    expect(await screen.findByText("Backend Engineer")).toBeInTheDocument();
    const stages = screen.getByRole("list", { name: "Applicants by stage" });
    expect(stages).toHaveTextContent("New: 2");
    expect(stages).toHaveTextContent("Shortlisted: 1");
    expect(screen.getByText("New in 7 days")).toBeInTheDocument();
    expect(await screen.findByTestId("employer-seats")).toHaveTextContent("2 of 5");
    expect(screen.getByTestId("plan-usage")).toHaveTextContent("company");
  });

  it("guides a new company to post its first job", async () => {
    mocks.getJobPostings.mockResolvedValue([]);
    renderPage();
    expect(await screen.findByRole("heading", { name: "Post your first job" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Post your first job" })).toHaveAttribute("href", "/app/employer/post-job");
  });

  it("asks an unverified company to verify first and loads no company data", async () => {
    mocks.getEmployerProfile.mockResolvedValue({ ...PROFILE, is_verified: false });
    mocks.getEmployerStats.mockClear();
    mocks.getEmployerBilling.mockClear();
    renderPage();
    expect(await screen.findByRole("button", { name: "Request verification" })).toBeInTheDocument();
    expect(mocks.getEmployerStats).not.toHaveBeenCalled();
    expect(mocks.getEmployerBilling).not.toHaveBeenCalled();
  });

  it("SHC-06: a failed stats call shows an error with Retry, not four zeros", async () => {
    mocks.getEmployerStats.mockRejectedValueOnce(Object.assign(new Error("boom"), { status: 500 }));
    renderPage();
    const retry = await screen.findByRole("button", { name: /retry/i });
    expect(screen.queryByText("Total Applicants")).toBeNull();
    fireEvent.click(retry);
    expect(await screen.findByText("Total Applicants")).toBeInTheDocument();
    expect(mocks.getEmployerStats).toHaveBeenCalledTimes(2);
  });

  it("shows unlimited seats honestly", async () => {
    mocks.getEmployerBilling.mockResolvedValue({ usage: { ...BILLING.usage, seats_limit: 0 } });
    renderPage();
    expect(await screen.findByTestId("employer-seats")).toHaveTextContent("2 used, no limit");
  });

  it.each(["en", "ar"])("has no axe violations (%s)", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    const { container } = renderPage();
    await screen.findByText("Backend Engineer");
    await screen.findByTestId("employer-seats");
    if (lang === "ar") expect(screen.getByText("طلبات جديدة خلال 7 أيام")).toBeInTheDocument();
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`)).toEqual([]);
    expect(container.innerHTML).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|text-left|text-right)-/);
  });

  it("has no axe violations on the verify screen (ar)", async () => {
    mocks.lang = "ar";
    mocks.getEmployerProfile.mockResolvedValue({ ...PROFILE, is_verified: false });
    const { container } = renderPage();
    await screen.findByRole("button", { name: "طلب التحقق" });
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => v.id)).toEqual([]);
  });
});
