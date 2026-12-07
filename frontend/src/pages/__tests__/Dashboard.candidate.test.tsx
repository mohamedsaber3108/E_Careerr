/** Candidate dashboard: server completeness with next-step links, tracked applications summary, CV-first start. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import Dashboard from "../Dashboard";
import { nextSteps, summarise } from "@/components/dashboard/CandidateCards";

const mocks = vi.hoisted(() => ({ getCompletion: vi.fn(), apiRequest: vi.fn(), getRecommendations: vi.fn(), lang: "en" }));

vi.mock("@/services/profile", () => ({ profileApi: { getCompletion: mocks.getCompletion } }));
vi.mock("@/services/client", () => ({ apiRequest: mocks.apiRequest, ApiError: class extends Error {} }));
vi.mock("@/services/recommendations", () => ({ getRecommendations: mocks.getRecommendations }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ user: { name: "Sara Ali" } }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/components/dashboard/DailyPicks", () => ({ DailyPicks: () => <div data-testid="daily-picks-slot" /> }));

const section = (complete: boolean, weight: number, label: string) => ({ complete, weight, label });
const NEW_USER = {
  total_score: 0, is_complete: false,
  sections: {
    cv: section(false, 30, "CV Upload"), skills: section(false, 20, "Skills"), experience: section(false, 15, "Experience"),
    education: section(false, 15, "Education"), preferences: section(false, 10, "Job Preferences"),
    portfolio: section(false, 5, "Portfolio"), languages: section(false, 5, "Languages"),
  },
};
const HALF = {
  total_score: 65, is_complete: true,
  sections: { ...NEW_USER.sections, cv: section(true, 30, "CV Upload"), skills: section(true, 20, "Skills"), experience: section(true, 15, "Experience") },
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><Dashboard /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("candidate dashboard", () => {
  beforeEach(() => {
    mocks.lang = "en";
    mocks.getCompletion.mockReset();
    mocks.apiRequest.mockReset();
    mocks.getRecommendations.mockResolvedValue({ recommendations: [] });
    mocks.apiRequest.mockResolvedValue([]);
  });

  it("guides a brand-new user to upload a CV first, above today's picks", async () => {
    mocks.getCompletion.mockResolvedValue(NEW_USER);
    renderPage();
    const start = await screen.findByTestId("start-here");
    expect(start).toHaveTextContent("Start here: upload your CV");
    const picks = screen.getByTestId("daily-picks-slot");
    expect(start.compareDocumentPosition(picks) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(await screen.findByText(/No applications tracked yet/)).toBeInTheDocument();
  });

  it("lists missing items as next-step links, heaviest first", async () => {
    mocks.getCompletion.mockResolvedValue(HALF);
    renderPage();
    const strength = await screen.findByTestId("profile-strength");
    expect(strength).toHaveTextContent("65%");
    const links = Array.from(strength.querySelectorAll("ul a")).map((a) => a.textContent);
    expect(links[0]).toBe("Add your education");
    expect(links).toContain("Set your goals: target roles and locations");
    expect(links).not.toContain("Upload your CV");
    expect(screen.queryByTestId("start-here")).toBeNull();
  });

  it("summarises tracked applications by status", async () => {
    mocks.getCompletion.mockResolvedValue(HALF);
    mocks.apiRequest.mockResolvedValue([
      { id: 1, status: "pending" }, { id: 2, status: "interview" }, { id: 3, status: "accepted" }, { id: 4, status: "rejected" },
    ]);
    renderPage();
    const box = await screen.findByTestId("apps-summary");
    await vi.waitFor(() => expect(box.querySelectorAll("dd")).toHaveLength(3));
    const values = Array.from(box.querySelectorAll("dd")).map((d) => d.textContent);
    expect(values).toEqual(["4", "1", "1"]);
  });

  it("pure helpers: next steps follow weight; offers count accepted", () => {
    expect(nextSteps(NEW_USER, false)[0]).toMatchObject({ key: "cv", to: "/app/onboarding" });
    expect(nextSteps(NEW_USER, true)[0].label).toBe("ارفع سيرتك الذاتية");
    expect(summarise([{ id: 1, status: "accepted" }, { id: 2, status: "offer" }])).toEqual({ applied: 2, interview: 0, offer: 2 });
  });

  it.each(["en", "ar"])("has no axe violations for a new user (%s)", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    mocks.getCompletion.mockResolvedValue(NEW_USER);
    const { container } = renderPage();
    await screen.findByTestId("start-here");
    if (lang === "ar") expect(screen.getByText("ابدأ من هنا: ارفع سيرتك الذاتية")).toBeInTheDocument();
    await screen.findByTestId("apps-summary");
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`)).toEqual([]);
    expect(container.innerHTML).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|text-left|text-right)-/);
  });
});
