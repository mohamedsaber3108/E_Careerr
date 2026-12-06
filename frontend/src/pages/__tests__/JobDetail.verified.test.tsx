/**
 * O19-8.2: an unverified job never says it can be applied to on the
 * employer site, and never links there. Verified means BOTH
 * apply_url_verified and a non-empty direct_apply_url (lib/apply-url.ts).
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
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
vi.mock("@/hooks/use-saved-jobs", () => ({
  useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }),
}));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({
  usePageMeta: vi.fn(),
  useJobStructuredData: vi.fn(),
  useBreadcrumbStructuredData: vi.fn(),
}));
vi.mock("@/components/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock("@/components/MatchScoreCard", () => ({ MatchScoreCard: () => null }));
vi.mock("@/components/TailorResumePanel", () => ({ TailorResumePanel: () => null }));
vi.mock("@/components/InsiderConnectionsCard", () => ({ InsiderConnectionsCard: () => null }));
vi.mock("@/components/QuickApplyPanel", () => ({ QuickApplyPanel: () => <div>quick-apply-panel</div> }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));

const EMPLOYER = "https://careers.example.com/jobs/42";

function job(over: Record<string, unknown>) {
  return {
    id: 42,
    uuid: "u-42",
    slug: "backend-engineer",
    title: "Backend Engineer",
    company_name: "Example",
    company: { id: 1, name: "Example", slug: "example" },
    location: "Cairo",
    location_type: "onsite",
    experience_level: "mid",
    industry: "technology",
    description: "Build things.",
    posted_at: "2026-11-01T00:00:00Z",
    source_url: "https://board.example.net/view/42",
    source_name: "Board",
    ats_platform: "greenhouse",
    tags: [],
    ...over,
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/app/jobs/backend-engineer"]}>
      <Routes>
        <Route path="/app/jobs/:id" element={<JobDetail />} />
      </Routes>
    </MemoryRouter>
  );
}

function employerLinks() {
  return Array.from(document.querySelectorAll("a")).filter((a) =>
    (a.getAttribute("href") ?? "").startsWith("https://careers.example.com")
  );
}

describe("JobDetail apply verification (O19-8.2)", () => {
  beforeEach(() => mocks.fetchJobBySlug.mockReset());

  it.each([
    ["not verified, URL present", { apply_url_verified: false, direct_apply_url: EMPLOYER }],
    ["verified flag but no URL", { apply_url_verified: true, direct_apply_url: "" }],
    ["no flag, no URL", {}],
  ])("%s: no employer-site claim, no employer link, no quick apply", async (_name, over) => {
    mocks.fetchJobBySlug.mockResolvedValue(job(over));
    renderPage();
    expect(await screen.findByRole("heading", { name: "Backend Engineer" })).toBeInTheDocument();

    expect(screen.queryByText("Apply directly at company website")).toBeNull();
    expect(screen.queryByText("Direct Apply")).toBeNull();
    expect(screen.queryByText("Apply Now")).toBeNull();
    expect(screen.queryByText("quick-apply-panel")).toBeNull();
    expect(employerLinks()).toHaveLength(0);
    expect(screen.getAllByText("Apply link not verified yet").length).toBeGreaterThan(0);
  });

  it("verified with URL: says so and links only to the employer URL", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(
      job({ can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER, apply_url_checked_at: "2026-11-28T10:00:00Z" })
    );
    renderPage();
    expect(await screen.findByRole("heading", { name: "Backend Engineer" })).toBeInTheDocument();

    expect(screen.getByText("Apply directly at company website")).toBeInTheDocument();
    expect(screen.getByText("Direct Apply")).toBeInTheDocument();
    expect(employerLinks().length).toBeGreaterThan(0);
    for (const a of employerLinks()) expect(a.getAttribute("href")).toBe(EMPLOYER);
    expect(screen.getAllByText(/Apply link checked on/).length).toBeGreaterThan(0);
    const boardLinks = Array.from(document.querySelectorAll("a")).filter((a) =>
      (a.getAttribute("href") ?? "").startsWith("https://board.example.net")
    );
    expect(boardLinks).toHaveLength(0);
  });
});
