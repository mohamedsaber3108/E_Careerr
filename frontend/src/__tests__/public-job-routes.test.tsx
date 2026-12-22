/**
 * Owner decision: /jobs, /jobs/:id and /companies/:id are public and indexable. These tests mount the real route
 * table (AnimatedRoutes from App.tsx, with RequireAuth) for a signed-out visitor and check that the pages render,
 * nobody is sent to /login, no auth-only call is made, and the verified employer link is visible.
 * The in-app /app/jobs/:id copy stays behind sign-in.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { AnimatedRoutes } from "../App";

const mocks = vi.hoisted(() => ({
  fetchJobBySlug: vi.fn(),
  fetchSimilarJobs: vi.fn(),
  fetchJobs: vi.fn(),
  fetchCompanyBySlug: vi.fn(),
  logApplyClick: vi.fn(),
  apiRequest: vi.fn(),
  fetchSavedJobs: vi.fn(),
  getMatchBreakdown: vi.fn(),
}));

vi.mock("@/i18n/ready", () => ({ i18nReady: Promise.resolve(null) }));
vi.mock("@/hooks/use-auth", () => ({
  AuthProvider: ({ children }: { children: React.ReactNode }) => children,
  useAuth: () => ({ isAuthenticated: false, isLoading: false, user: null }),
}));
vi.mock("@/hooks/use-theme", () => ({
  ThemeProvider: ({ children }: { children: React.ReactNode }) => children,
  useTheme: () => ({ lang: "en", dir: "ltr" }),
}));
vi.mock("@/hooks/use-i18n", () => ({ useI18nSync: () => {} }));
vi.mock("@/components/motion/RouteTransition", () => ({ RouteTransition: ({ children }: { children: React.ReactNode }) => children }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn(), useBreadcrumbStructuredData: vi.fn() }));
vi.mock("../pages/Index", () => ({ default: () => <p>landing</p> }));
vi.mock("../pages/Login", () => ({ default: () => <p>login page</p> }));
vi.mock("@/services/client", async (orig) => ({ ...(await orig<typeof import("@/services/client")>()), apiRequest: mocks.apiRequest }));
vi.mock("@/services/userdata", () => ({ fetchSavedJobs: mocks.fetchSavedJobs, saveJob: vi.fn(), unsaveJob: vi.fn() }));
vi.mock("@/services/recommendations", () => ({ getMatchBreakdown: mocks.getMatchBreakdown }));
vi.mock("@/services/phase5", () => ({ tailorResume: vi.fn(), getInsiderConnections: vi.fn(), prepareQuickApply: vi.fn(), recordQuickApply: vi.fn() }));
vi.mock("@/services/jobs", async (orig) => ({
  ...(await orig<typeof import("@/services/jobs")>()),
  fetchJobBySlug: mocks.fetchJobBySlug,
  fetchSimilarJobs: mocks.fetchSimilarJobs,
  fetchJobs: mocks.fetchJobs,
  fetchCompanyBySlug: mocks.fetchCompanyBySlug,
  fetchCompanyInsight: () => Promise.reject(new Error("off")),
  logApplyClick: mocks.logApplyClick,
  answerApplyFollowup: vi.fn(),
}));

/** The first lazy route chunk can take longer than the 1 s default to load on a busy machine. */
const SLOW = { timeout: 8000 };
const EMPLOYER_URL = "https://careers.example.com/jobs/42";

const JOB = {
  id: 42, uuid: "u-42", slug: "backend-engineer", title: "Backend Engineer", company_name: "Example", company_slug: "example",
  company: { id: 1, name: "Example", slug: "example" }, location: "Cairo", location_type: "onsite",
  experience_level: "mid", industry: "technology", description: "Build things. ".repeat(10), posted_at: "2026-11-01T00:00:00Z",
  source_url: null, tags: [], new_job_page: false, can_apply_direct: true, apply_url_verified: true,
  direct_apply_url: EMPLOYER_URL, ats_platform: null,
  fit_skills: { matched: [], near: [], missing: [] }, ai_summary: null,
};

/** Every generic API call except the cookie-consent lookup and the public source list for the Jobs source filter. */
const authOnlyCalls = () => mocks.apiRequest.mock.calls.map((c) => String(c[0])).filter((p) => !p.startsWith("/legal/") && p !== "/jobs/sources/");

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AnimatedRoutes />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("public job and company routes, signed out, real route table", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => m.mockReset());
    mocks.fetchJobBySlug.mockResolvedValue(JOB);
    mocks.fetchSimilarJobs.mockResolvedValue([]);
    mocks.fetchJobs.mockResolvedValue({ results: [JOB], count: 1 });
    mocks.fetchCompanyBySlug.mockResolvedValue({ id: 1, name: "Example", slug: "example", is_verified: true, snippet: "We build." });
    mocks.apiRequest.mockResolvedValue({});
  });

  it("/jobs renders the list with no sign-in redirect and no auth-only call", async () => {
    renderAt("/jobs");
    expect(await screen.findByText("Backend Engineer", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/jobs");
    expect(screen.queryByText("login page")).toBeNull();
    expect(authOnlyCalls()).toEqual([]);
    expect(mocks.fetchSavedJobs).not.toHaveBeenCalled();
    // List cards link to the public page, not the gated in-app copy.
    expect(screen.getByRole("link", { name: "Backend Engineer" })).toHaveAttribute("href", "/jobs/backend-engineer");
  });

  it("/jobs/:id, classic page, shows the verified employer link and makes no auth-only call", async () => {
    renderAt("/jobs/backend-engineer");
    expect(await screen.findByRole("heading", { name: "Backend Engineer" }, SLOW)).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/jobs/backend-engineer");
    expect(screen.queryByText("login page")).toBeNull();
    expect(document.querySelectorAll(`a[href="${EMPLOYER_URL}"]`).length).toBeGreaterThan(0);
    expect(authOnlyCalls()).toEqual([]);
    expect(mocks.getMatchBreakdown).not.toHaveBeenCalled();
    expect(mocks.fetchSavedJobs).not.toHaveBeenCalled();
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
  });

  it("/jobs/:id, v2 page, shows the verified employer link and makes no auth-only call", async () => {
    mocks.fetchJobBySlug.mockResolvedValue({ ...JOB, new_job_page: true, posted_ago: "2 days ago", company_open_roles: 0, company_snapshot: null });
    renderAt("/jobs/backend-engineer");
    expect(await screen.findByRole("heading", { name: "Backend Engineer" }, SLOW)).toBeInTheDocument();
    expect(screen.queryByText("login page")).toBeNull();
    expect(document.querySelectorAll(`a[href="${EMPLOYER_URL}"]`).length).toBeGreaterThan(0);
    expect(authOnlyCalls()).toEqual([]);
    expect(mocks.getMatchBreakdown).not.toHaveBeenCalled();
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
  });

  it("/companies/:id renders with no sign-in redirect and no auth-only call", async () => {
    renderAt("/companies/example");
    expect(await screen.findByRole("heading", { name: "Example" }, SLOW)).toBeInTheDocument();
    expect(screen.queryByText("login page")).toBeNull();
    expect(authOnlyCalls()).toEqual([]);
    expect(mocks.fetchSavedJobs).not.toHaveBeenCalled();
  });

  it("the in-app copies stay behind sign-in", async () => {
    renderAt("/app/jobs/backend-engineer");
    expect(await screen.findByText("login page", {}, SLOW)).toBeInTheDocument();
    expect(screen.getByTestId("where")).toHaveTextContent("/login");
    expect(mocks.fetchJobBySlug).not.toHaveBeenCalled();
  });
});
