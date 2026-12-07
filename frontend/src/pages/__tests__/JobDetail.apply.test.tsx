/**
 * O19-8.2 + 8.3: one apply rule for both buttons (sidebar and phone bar).
 * on_platform opens the form; external is a link to the verified employer
 * URL and only logs the click; unverified and expired give no apply action.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import JobDetail from "../JobDetail";
import { applyMode } from "@/lib/apply-url";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  fetchJobBySlug: vi.fn(),
  logApplyClick: vi.fn(),
  submitApplication: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/jobs", () => ({
  fetchJobBySlug: mocks.fetchJobBySlug,
  fetchSimilarJobs: vi.fn().mockResolvedValue([]),
  logApplyClick: mocks.logApplyClick,
  submitApplication: mocks.submitApplication,
}));
vi.mock("@/hooks/use-saved-jobs", () => ({
  useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }),
}));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/hooks/use-seo", () => ({
  usePageMeta: vi.fn(), useJobStructuredData: vi.fn(), useBreadcrumbStructuredData: vi.fn(),
}));
vi.mock("@/components/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));
vi.mock("@/components/MatchScoreCard", () => ({ MatchScoreCard: () => null }));
vi.mock("@/components/TailorResumePanel", () => ({ TailorResumePanel: () => null }));
vi.mock("@/components/InsiderConnectionsCard", () => ({ InsiderConnectionsCard: () => null }));
vi.mock("@/components/QuickApplyPanel", () => ({ QuickApplyPanel: () => null }));
vi.mock("@/components/rashid/AskRashidButton", () => ({ AskRashidCard: () => null }));

const EMPLOYER = "https://careers.example.com/jobs/7";

function job(over: Record<string, unknown>) {
  return {
    id: 7, uuid: "u-7", slug: "data-analyst", title: "Data Analyst", company_name: "Acme",
    company: { id: 1, name: "Acme", slug: "acme" }, location: "Cairo", location_type: "onsite",
    experience_level: "mid", industry: "technology", description: "Analyse.", posted_at: "2026-11-01T00:00:00Z",
    source_url: "https://board.example.net/7", source_name: "Board", tags: [], custom_form_fields: [],
    ...over,
  };
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/app/jobs/data-analyst"]}>
      <Routes><Route path="/app/jobs/:id" element={<JobDetail />} /></Routes>
    </MemoryRouter>
  );
}

const applyButtons = () => screen.getAllByText(/^(Apply Now|قدّم الآن)$/).map((el) => el.closest("a, button") as HTMLElement);

describe("applyMode", () => {
  it.each([
    ["expired wins", { on_platform_apply: true, can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER }, true, "expired"],
    ["on platform", { on_platform_apply: true }, false, "on_platform"],
    ["on platform over verified URL", { on_platform_apply: true, can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER }, false, "on_platform"],
    ["verified URL", { can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER }, false, "external"],
    ["flag without URL", { apply_url_verified: true, direct_apply_url: "" }, false, "unverified"],
    ["nothing", {}, false, "unverified"],
  ])("%s", (_n, over, expired, kind) => {
    expect(applyMode({ source_url: "x", ...over }, expired).kind).toBe(kind);
  });
});

describe("JobDetail Apply buttons", () => {
  beforeEach(() => {
    mocks.fetchJobBySlug.mockReset();
    mocks.logApplyClick.mockReset().mockResolvedValue({ source_url: null });
    mocks.submitApplication.mockReset();
    mocks.lang = "en";
  });

  it("on-platform: both buttons are buttons that open the form, no link out", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ on_platform_apply: true }));
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    const buttons = applyButtons();
    expect(buttons).toHaveLength(2);
    for (const b of buttons) expect(b.tagName).toBe("BUTTON");
    fireEvent.click(buttons[1]);
    expect(await screen.findByText(/Apply to/)).toBeInTheDocument();
    expect(mocks.logApplyClick).not.toHaveBeenCalled();
  });

  it("external: both buttons link to the employer URL and log the click once each", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER }));
    const open = vi.spyOn(window, "open").mockImplementation(() => null);
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    const links = applyButtons();
    expect(links).toHaveLength(2);
    for (const a of links) {
      expect(a.tagName).toBe("A");
      expect(a.getAttribute("href")).toBe(EMPLOYER);
    }
    fireEvent.click(links[1]);
    expect(mocks.logApplyClick).toHaveBeenCalledTimes(1);
    expect(open).not.toHaveBeenCalled();
    open.mockRestore();
  });

  it("expired on-platform job: no apply button, no form, Expired shown", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ on_platform_apply: true, deadline: "2020-01-01" }));
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    expect(screen.queryByText("Apply Now")).toBeNull();
    expect(screen.getAllByText(/^(Listing Expired|Expired)$/).length).toBe(2);
    expect(screen.queryByText(/Apply to/)).toBeNull();
  });

  it("expired verified job: no link out, Expired shown", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ can_apply_direct: true, apply_url_verified: true, direct_apply_url: EMPLOYER, deadline: "2020-01-01" }));
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    expect(screen.queryByText("Apply Now")).toBeNull();
    const out = Array.from(document.querySelectorAll("a")).filter((a) => a.getAttribute("href") === EMPLOYER);
    expect(out).toHaveLength(0);
  });

  it("on-platform wording replaces the not-verified line (EN and AR)", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ on_platform_apply: true }));
    const { unmount } = renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    expect(screen.getByText("Apply here on E-Career. Your application goes to the employer.")).toBeInTheDocument();
    expect(screen.getByText("Apply on E-Career")).toBeInTheDocument();
    expect(screen.queryByText("Apply link not verified yet")).toBeNull();
    expect(screen.queryByText("Not verified yet")).toBeNull();
    unmount();
    mocks.lang = "ar";
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    expect(screen.getByText("قدّم هنا عبر E-Career. يصل طلبك إلى صاحب العمل.")).toBeInTheDocument();
  });

  it("unverified: no Apply Now at all", async () => {
    mocks.fetchJobBySlug.mockResolvedValue(job({ apply_url_verified: true, direct_apply_url: "" }));
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    expect(screen.queryByText("Apply Now")).toBeNull();
  });

  it("Arabic: a refused on-platform submit shows the Arabic reason", async () => {
    mocks.lang = "ar";
    mocks.fetchJobBySlug.mockResolvedValue(job({ on_platform_apply: true }));
    mocks.submitApplication.mockRejectedValue(
      new ApiError("This job does not take applications on E-Career.", 403, { errors: { code: "on_platform_apply_not_offered" } })
    );
    renderPage();
    await screen.findByRole("heading", { name: "Data Analyst" });
    fireEvent.click(applyButtons()[0]);
    fireEvent.click(await screen.findByRole("button", { name: /إرسال الطلب|تقديم الطلب|Submit/ }));
    await waitFor(() => expect(mocks.submitApplication).toHaveBeenCalled());
    expect(await screen.findByText(/لا تقبل هذه الوظيفة الطلبات عبر E-Career/)).toBeInTheDocument();
  });
});
