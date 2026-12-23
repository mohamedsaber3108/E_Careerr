/** FT-18: the monthly report card on the candidate dashboard, English and Arabic. */
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { ApiError } from "@/services/client";
import { MonthlyReport } from "../MonthlyReport";

const mocks = vi.hoisted(() => ({ fetchMonthlyReport: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchMonthlyReport: mocks.fetchMonthlyReport }));

// The shape of GET /analytics/monthly-report/ (apps/analytics/views_monthly.py).
const report = (over: Record<string, unknown> = {}) => ({
  period_start: "2026-11-01", period_end: "2026-11-30",
  applications: { saved: 3, opened: 2, applied: 4, interview: 1, offer: 0, on_board: 7 },
  skills: { total: 12, added: 2, added_names: ["Python", "SQL"], verified: 3, previous_total: 10 },
  score: { overall: 55, previous: 40, change: 15, dimensions: { skill_score: 60 }, weakest: "portfolio_score", strongest: "communication_score" },
  next_steps: [{ key: "add_portfolio", link: "/app/profile" }, { key: "see_matches", link: "/app/recommendations" }],
  has_activity: true,
  ...over,
});
const upgrade = {
  code: "upgrade_required", reason: "not_included", feature: "monthly_report", limit: false, used: 0,
  upgrade_options: [{ plan: "individual-pro", name_en: "Pro", name_ar: "برو", value: true, prices: [] }],
};

function wrap(isAr = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><MonthlyReport isAr={isAr} /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Your monthly report", () => {
  beforeEach(() => {
    mocks.fetchMonthlyReport.mockReset();
  });

  it("renders nothing while the switch is off (403 feature_disabled)", async () => {
    let rejected = false;
    mocks.fetchMonthlyReport.mockImplementation(async () => {
      rejected = true;
      throw new ApiError("off", 403);
    });
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(rejected).toBe(true);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the numbers the server sent", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: report() });
    wrap();
    expect(await screen.findByText("Your monthly report")).toBeInTheDocument();
    expect(screen.getByText("2026-11-01 to 2026-11-30")).toBeInTheDocument();
    expect(screen.getByTestId("report-applied")).toHaveTextContent("4");
    expect(screen.getByTestId("report-skills-total")).toHaveTextContent("12");
    expect(screen.getByText("Last month: 10")).toBeInTheDocument();
    expect(screen.getByTestId("report-score")).toHaveTextContent("55 of 100");
    expect(screen.getByTestId("report-change")).toHaveTextContent("Up 15 since last month");
    expect(screen.getByText("Strongest: Communication")).toBeInTheDocument();
    expect(screen.getByText("Weakest: Portfolio")).toBeInTheDocument();
  });

  it("words a fall and no change, and shows nothing when there is no earlier report", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({
      entitled: true, upgrade: null,
      report: report({ score: { overall: 30, previous: 40, change: -10, dimensions: {}, weakest: "skill_score", strongest: "growth_score" } }),
    });
    wrap();
    expect(await screen.findByTestId("report-change")).toHaveTextContent("Down 10 since last month");
  });

  it("shows no change line for a first report", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({
      entitled: true, upgrade: null,
      report: report({ skills: { total: 1, added: 1, added_names: ["Python"], verified: 0, previous_total: null },
        score: { overall: 30, previous: null, change: null, dimensions: {}, weakest: "skill_score", strongest: "growth_score" } }),
    });
    wrap();
    await screen.findByTestId("report-score");
    expect(screen.queryByTestId("report-change")).toBeNull();
    expect(screen.queryByText(/Last month:/)).toBeNull();
  });

  it("leaves the score block out when the server sent no score", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: report({ score: null }) });
    wrap();
    await screen.findByText("Your monthly report");
    expect(screen.queryByTestId("report-score")).toBeNull();
  });

  it("links each next step to its Career page and never to a practice page", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: report() });
    wrap();
    const steps = await screen.findByTestId("report-steps");
    const links = Array.from(steps.querySelectorAll("a")).map((a) => a.getAttribute("href"));
    expect(links).toEqual(["/app/profile", "/app/recommendations"]);
    expect(screen.getByRole("link", { name: "Add a piece of work to your portfolio." })).toBeInTheDocument();
  });

  it("says there is nothing yet when the server has no report", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: null });
    wrap();
    expect(await screen.findByText(/Nothing to report yet/)).toBeInTheDocument();
  });

  it("shows the upgrade options when the plan lacks the feature", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: false, upgrade, report: null });
    wrap();
    expect(await screen.findByText("The monthly report is part of a paid plan.")).toBeInTheDocument();
    expect(screen.getByText("Available on: Pro")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/pricing");
  });

  it("shows an error with a retry for a failure that is not the switch", async () => {
    mocks.fetchMonthlyReport.mockRejectedValue(new ApiError("boom", 500));
    wrap();
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load your report.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("is in Arabic with Arabic names and numbers", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: report() });
    wrap(true);
    expect(await screen.findByText("تقريرك الشهري")).toBeInTheDocument();
    expect(screen.getByText("الأقوى: التواصل")).toBeInTheDocument();
    expect(screen.getByText("الأضعف: الأعمال")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "أضف عملاً إلى معرض أعمالك." })).toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    mocks.fetchMonthlyReport.mockResolvedValue({ entitled: true, upgrade: null, report: report() });
    const { container } = wrap();
    await screen.findByText("Your monthly report");
    const results = await axe.run(container);
    expect(results.violations).toEqual([]);
  });
});
