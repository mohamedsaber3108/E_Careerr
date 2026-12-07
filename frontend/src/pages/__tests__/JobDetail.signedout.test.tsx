/** Signed-out visitors see the verified employer link; Save and Tailor go to sign-in with a return URL; no auth-only call is made. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";

import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import JobDetail from "../JobDetail";

const mocks = vi.hoisted(() => ({
  fetchJobBySlug: vi.fn(),
  fetchSimilarJobs: vi.fn(),
  logApplyClick: vi.fn(),
  submitApplication: vi.fn(),
  save: vi.fn(),
  remove: vi.fn(),
  apiRequest: vi.fn(),
  tailor: vi.fn(),
  lang: "en",
}));

vi.mock("@/services/jobs", () => ({
  fetchJobBySlug: mocks.fetchJobBySlug,
  fetchSimilarJobs: mocks.fetchSimilarJobs,
  logApplyClick: mocks.logApplyClick,
  submitApplication: mocks.submitApplication,
  answerApplyFollowup: vi.fn(),
}));
vi.mock("@/services/client", async (orig) => ({ ...(await orig<typeof import("@/services/client")>()), apiRequest: mocks.apiRequest }));
vi.mock("@/services/phase5", () => ({ tailorResume: mocks.tailor, getInsiderConnections: vi.fn(), prepareQuickApply: vi.fn(), recordQuickApply: vi.fn() }));
vi.mock("@/services/recommendations", () => ({ getMatchBreakdown: vi.fn() }));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: mocks.save, remove: mocks.remove }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn(), useBreadcrumbStructuredData: vi.fn() }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: false, user: null }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));

const JOB = {
  id: 42, uuid: "u-42", slug: "backend-engineer", title: "Backend Engineer", company_name: "Example",
  company: { id: 1, name: "Example", slug: "example" }, location: "Cairo", location_type: "onsite",
  experience_level: "mid", industry: "technology", description: "Build things.", posted_at: "2026-11-01T00:00:00Z",
  source_url: null, tags: [], new_job_page: false, can_apply_direct: true, apply_url_verified: true,
  direct_apply_url: "https://careers.example.com/jobs/42", ats_platform: "greenhouse",
};

/** Every generic API call except the cookie-consent lookup (public, made by the analytics helper). */
const authOnlyCalls = () => mocks.apiRequest.mock.calls.map((c) => String(c[0])).filter((p) => !p.startsWith("/legal/"));

function LoginProbe() {
  const loc = useLocation();
  return <div data-testid="login">{(loc.state as { from?: string } | null)?.from}</div>;
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/jobs/backend-engineer?ref=x"]}>
      <Routes>
        <Route path="/jobs/:id" element={<JobDetail />} />
        <Route path="/login" element={<LoginProbe />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("JobDetail signed out", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.fetchJobBySlug.mockResolvedValue(JOB);
    mocks.fetchSimilarJobs.mockResolvedValue([]);
  });

  it("makes no auth-only call on load, shows the verified employer link, and offers sign-in instead of the tailor panel", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    expect(authOnlyCalls()).toEqual([]);
    expect(mocks.tailor).not.toHaveBeenCalled();
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
    expect(mocks.save).not.toHaveBeenCalled();
    expect(document.querySelectorAll('a[href="https://careers.example.com/jobs/42"]').length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sign in to tailor your CV for this job.").length).toBeGreaterThan(0);
  });

  it("Apply follows the employer link and logs nothing while signed out", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    const link = document.querySelector('a[href="https://careers.example.com/jobs/42"]') as HTMLAnchorElement;
    fireEvent.click(link);
    expect(screen.queryByTestId("login")).toBeNull();
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
    expect(authOnlyCalls()).toEqual([]);
  });

  it("Apply on an on-platform job opens sign-in with the return URL", async () => {
    mocks.fetchJobBySlug.mockResolvedValue({ ...JOB, on_platform_apply: true });
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    fireEvent.click(screen.getAllByRole("button", { name: /Apply Now/ })[0]);
    expect(await screen.findByTestId("login")).toHaveTextContent("/jobs/backend-engineer?ref=x");
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
  });

  it("Save opens sign-in and does not call the save endpoint", async () => {
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" })[0]);
    expect(await screen.findByTestId("login")).toBeInTheDocument();
    expect(mocks.save).not.toHaveBeenCalled();
    expect(authOnlyCalls()).toEqual([]);
  });

  it("Tailor prompt opens sign-in, in Arabic", async () => {
    mocks.lang = "ar";
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    fireEvent.click(screen.getByRole("button", { name: "سجّل الدخول لتخصيص السيرة" }));
    await waitFor(() => expect(screen.getByTestId("login")).toBeInTheDocument());
    expect(mocks.tailor).not.toHaveBeenCalled();
  });
});
