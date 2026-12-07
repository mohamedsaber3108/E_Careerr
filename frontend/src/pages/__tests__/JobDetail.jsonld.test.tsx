/** JobPosting JSON-LD is rendered on the job page only for jobs with a verified direct apply link. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import JobDetail from "../JobDetail";

const mocks = vi.hoisted(() => ({ fetchJobBySlug: vi.fn() }));

vi.mock("@/services/jobs", () => ({
  fetchJobBySlug: mocks.fetchJobBySlug,
  fetchSimilarJobs: vi.fn().mockResolvedValue([]),
  logApplyClick: vi.fn(),
  submitApplication: vi.fn(),
}));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: false, user: null }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/MatchScoreCard", () => ({ MatchScoreCard: () => null }));
vi.mock("@/components/TailorResumePanel", () => ({ TailorResumePanel: () => null }));
vi.mock("@/components/InsiderConnectionsCard", () => ({ InsiderConnectionsCard: () => null }));
vi.mock("@/components/QuickApplyPanel", () => ({ QuickApplyPanel: () => null }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));

const EMPLOYER = "https://careers.example.com/jobs/42";
const BOARD = "https://www.linkedin.com/jobs/view/42";

const job = (over: Record<string, unknown>) => ({
  id: 42, uuid: "u-42", slug: "backend-engineer", title: "Backend Engineer", company_name: "Example",
  company: { id: 1, name: "Example", slug: "example" }, location: "Cairo", location_type: "onsite",
  experience_level: "mid", industry: "technology", description: "Build things.", posted_at: "2026-11-01T00:00:00Z",
  source_url: BOARD, tags: [], new_job_page: false, ...over,
});

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/app/jobs/backend-engineer"]}>
      <Routes><Route path="/app/jobs/:id" element={<JobDetail />} /></Routes>
    </MemoryRouter>,
  );
}

const jsonLd = () => document.head.querySelector("script#job-jsonld");

describe("JobDetail JobPosting JSON-LD", () => {
  beforeEach(() => mocks.fetchJobBySlug.mockReset());
  afterEach(() => { document.head.innerHTML = ""; });

  it("renders valid JSON-LD for a verified direct-apply job, without any aggregator URL", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ apply_url_verified: true, direct_apply_url: EMPLOYER, can_apply_direct: true }));
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    const data = JSON.parse(jsonLd()!.textContent!);
    expect(data["@type"]).toBe("JobPosting");
    expect(data.directApply).toBe(true);
    expect(jsonLd()!.textContent).not.toContain("linkedin.com");
  });

  it.each([
    ["not verified, URL present", { apply_url_verified: false, direct_apply_url: EMPLOYER }],
    ["verified flag but no URL", { apply_url_verified: true, direct_apply_url: "" }],
    ["neither", {}],
  ])("renders no JSON-LD when %s", async (_name, over) => {
    mocks.fetchJobBySlug.mockResolvedValue(job(over));
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    expect(jsonLd()).toBeNull();
    // the canonical link is still set
    expect(document.head.querySelector('link[rel="canonical"]')).not.toBeNull();
  });

  it("renders no JSON-LD once the deadline has passed, but keeps it for a future deadline", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ apply_url_verified: true, direct_apply_url: EMPLOYER, can_apply_direct: true, deadline: "2020-01-01T00:00:00Z" }));
    const first = renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    expect(jsonLd()).toBeNull();
    first.unmount();
    mocks.fetchJobBySlug.mockResolvedValue(job({ apply_url_verified: true, direct_apply_url: EMPLOYER, can_apply_direct: true, deadline: "2999-01-01T00:00:00Z" }));
    renderPage();
    await screen.findByRole("heading", { name: "Backend Engineer" });
    expect(jsonLd()).not.toBeNull();
  });
});
