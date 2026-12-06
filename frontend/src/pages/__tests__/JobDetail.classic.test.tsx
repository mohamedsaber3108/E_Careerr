/** Classic (flag off) job detail page: json strings in en and ar, loading, not found, retryable error, axe. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import axe from "axe-core";
import JobDetail from "../JobDetail";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({ fetchJobBySlug: vi.fn(), lang: "en" }));

vi.mock("@/services/jobs", () => ({
  fetchJobBySlug: mocks.fetchJobBySlug,
  fetchSimilarJobs: vi.fn().mockResolvedValue([]),
  logApplyClick: vi.fn(),
  submitApplication: vi.fn(),
}));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn(), useJobStructuredData: vi.fn(), useBreadcrumbStructuredData: vi.fn() }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: false, user: null }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/MatchScoreCard", () => ({ MatchScoreCard: () => null }));
vi.mock("@/components/TailorResumePanel", () => ({ TailorResumePanel: () => null }));
vi.mock("@/components/InsiderConnectionsCard", () => ({ InsiderConnectionsCard: () => null }));
vi.mock("@/components/QuickApplyPanel", () => ({ QuickApplyPanel: () => null }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));

const JOB = {
  id: 42, uuid: "u-42", slug: "backend-engineer", title: "Backend Engineer", company_name: "Example",
  company: { id: 1, name: "Example", slug: "example" }, location: "Cairo", location_type: "onsite",
  experience_level: "mid", industry: "technology", description: "Build things.", posted_at: "2026-11-01T00:00:00Z",
  source_url: null, tags: [], new_job_page: false, apply_url_verified: false, direct_apply_url: "",
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/app/jobs/backend-engineer"]}>
      <Routes><Route path="/app/jobs/:id" element={<JobDetail />} /></Routes>
    </MemoryRouter>,
  );
}

describe("JobDetail classic path", () => {
  beforeEach(() => { mocks.fetchJobBySlug.mockReset(); mocks.lang = "en"; });

  it("shows a status while loading", () => {
    mocks.fetchJobBySlug.mockImplementation(() => new Promise(() => {}));
    renderPage();
    expect(screen.getByRole("status")).toHaveTextContent("Loading");
  });

  it("shows not found for a 404 and a retryable error for other failures, in Arabic", async () => {
    mocks.lang = "ar";
    mocks.fetchJobBySlug.mockRejectedValueOnce(new ApiError("gone", 404));
    const first = renderPage();
    expect(await screen.findByText("الوظيفة غير موجودة")).toBeInTheDocument();
    first.unmount();
    mocks.fetchJobBySlug.mockRejectedValueOnce(new ApiError("down", 500));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذّر تحميل هذه الوظيفة");
    mocks.fetchJobBySlug.mockResolvedValue(JOB);
    screen.getByRole("button", { name: "حاول مرة أخرى" }).click();
    expect(await screen.findByRole("heading", { name: "Backend Engineer" })).toBeInTheDocument();
  });

  it.each(["en", "ar"])("has no axe violations (%s) and no physical left/right classes", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    mocks.fetchJobBySlug.mockResolvedValue(JOB);
    const { container } = renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    const result = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`)).toEqual([]);
    expect(container.innerHTML).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|text-left|text-right)-/);
  });

  it("renders Arabic section labels from the json file", async () => {
    mocks.lang = "ar";
    mocks.fetchJobBySlug.mockResolvedValue(JOB);
    renderPage();
    expect(await screen.findByText("الوصف")).toBeInTheDocument();
  });
});
