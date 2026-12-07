/** Product rule 2 on the full v2 page: every part present, honest summary, real endpoints, axe in en and ar. */
import { render, screen, fireEvent } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { JobPageV2 } from "../JobPageV2";
import { plainExcerpt } from "../JobSummary";

const mocks = vi.hoisted(() => ({
  generateCoverLetter: vi.fn(),
  tailorResume: vi.fn(),
  getMatchBreakdown: vi.fn(),
  signedIn: true,
}));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: mocks.signedIn }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/services/coverLetters", () => ({ generateCoverLetter: mocks.generateCoverLetter }));
vi.mock("@/services/phase5", () => ({ tailorResume: mocks.tailorResume }));
vi.mock("@/services/recommendations", () => ({ getMatchBreakdown: mocks.getMatchBreakdown }));
vi.mock("@/services/client", () => ({ apiRequest: vi.fn(), ApiError: class extends Error {} }));
vi.mock("@/services/jobs", () => ({ logApplyClick: vi.fn(), answerApplyFollowup: vi.fn() }));

const DESCRIPTION = "We build payment APIs for Egyptian merchants. You will own the settlement service end to end. ".repeat(6);

const job = (over: Record<string, unknown> = {}) => ({
  uuid: "u-1", slug: "backend", title: "Backend Engineer", description: DESCRIPTION,
  location: "Cairo", location_type: "onsite", experience_level: "mid", posted_ago: "2 days ago",
  salary_display: null, salary_estimate: { min: 40000, max: 60000, currency: "EGP" },
  company: { name: "Acme", slug: "acme" }, company_open_roles: 3,
  company_snapshot: { size: "51-200", median_response_hours: 30 },
  fit_skills: { matched: ["python"], near: ["django"], missing: ["kafka"] },
  ai_summary: null, can_apply_direct: true, direct_apply_url: "https://acme.example/careers/1",
  ...over,
});

function renderPage(isAr = false, over: Record<string, unknown> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><JobPageV2 job={job(over) as never} isAr={isAr} verifiedLabel="Link verified 2 hours ago" /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("job page v2, product rule 2", () => {
  beforeEach(() => {
    mocks.signedIn = true;
    mocks.generateCoverLetter.mockReset();
    mocks.getMatchBreakdown.mockResolvedValue({
      overall_score: 72, breakdown: {}, strengths: [], gaps: [], recommendation: "Good base", improvement_tips: [],
      matched_requirements: ["python"], missing_requirements: ["django", "kafka"],
    });
  });

  it("shows fit groups, labelled estimate, snapshot, verified line, and the original description collapsed", async () => {
    renderPage();
    expect(await screen.findByText("django")).toBeInTheDocument();
    expect(screen.getByText("Skills you are close to")).toBeInTheDocument();
    expect(screen.getByText("Skills to build")).toBeInTheDocument();
    expect(screen.getByText(/Estimate: 40,000–60,000 EGP/)).toBeInTheDocument();
    expect(screen.getByText("51-200")).toBeInTheDocument();
    expect(screen.getByText("Link verified 2 hours ago")).toBeInTheDocument();
    const details = screen.getByText("Original description").closest("details")!;
    expect(details.open).toBe(false);
  });

  it("without an AI summary shows a plain labelled excerpt of the real text, never an AI label", () => {
    renderPage();
    const excerpt = screen.getByTestId("job-excerpt");
    expect(excerpt).toHaveTextContent("We build payment APIs for Egyptian merchants.");
    expect(excerpt).toHaveTextContent("Excerpt from the employer's description");
    expect(screen.queryByText(/AI summary of the job description/)).toBeNull();
    expect(DESCRIPTION.replace(/\s+/g, " ")).toContain(plainExcerpt(DESCRIPTION).replace(/…$/, ""));
  });

  it("with an AI summary labels it as AI", () => {
    renderPage(false, { ai_summary: { text: "- Own settlements", is_ai: true } });
    expect(screen.getByText("Own settlements")).toBeInTheDocument();
    expect(screen.getByText(/AI summary of the job description/)).toBeInTheDocument();
    expect(screen.queryByTestId("job-excerpt")).toBeNull();
  });

  it("a summary the API does not mark as AI is shown as the plain excerpt, never labelled AI", () => {
    renderPage(false, { ai_summary: { text: "- Own settlements", is_ai: false } });
    expect(screen.queryByText(/AI summary of the job description/)).toBeNull();
    expect(screen.getByTestId("job-excerpt")).toBeInTheDocument();
  });

  it("drafts a cover letter through the real endpoint and labels it a draft", async () => {
    mocks.generateCoverLetter.mockResolvedValue({ id: "c1", content: "Dear Acme team", tone: "professional" });
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Draft a cover letter" }));
    expect(await screen.findByText("Dear Acme team")).toBeInTheDocument();
    expect(mocks.generateCoverLetter).toHaveBeenCalledWith("u-1");
    expect(screen.getByText(/Draft. Review and edit it/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in cover letters" })).toHaveAttribute("href", "/app/cover-letters");
  });

  it("shows an error when the cover letter draft fails", async () => {
    mocks.generateCoverLetter.mockRejectedValue(new Error("down"));
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Draft a cover letter" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not draft a cover letter.");
  });

  it("offers likely interview questions through Rashid", () => {
    renderPage();
    expect(screen.getByRole("heading", { name: "Likely interview questions" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Practise the interview with Rashid/ })).toBeInTheDocument();
  });

  it.each([false, true])("headings go down one level at a time, every button is named, no axe violations (isAr=%s)", async (isAr) => {
    document.documentElement.dir = isAr ? "rtl" : "ltr";
    const { container } = renderPage(isAr);
    await screen.findByText("django");
    const levels = Array.from(container.querySelectorAll("h1,h2,h3,h4,h5,h6")).map((h) => Number(h.tagName[1]));
    levels.forEach((lvl, i) => { if (i > 0) expect(lvl - levels[i - 1]).toBeLessThanOrEqual(1); });
    container.querySelectorAll("button").forEach((b) => {
      expect((b.textContent ?? "").trim() || b.getAttribute("aria-label")).toBeTruthy();
    });
    if (isAr) expect(screen.getByText("كيف تفوز بها")).toBeInTheDocument();
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 90)}`)).toEqual([]);
  });

  it("uses only logical spacing classes and theme tokens (RTL and dark/light safe)", async () => {
    const { container } = renderPage();
    await screen.findByText("django");
    const html = container.innerHTML;
    expect(html).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|left|right|text-left|text-right)-/);
    expect(html).not.toMatch(/class="[^"]*\b(bg-white|text-black|bg-black|text-white)\b/);
  });
});
