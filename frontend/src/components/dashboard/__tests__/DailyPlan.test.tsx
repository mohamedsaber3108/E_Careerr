/** Spec 14 E2: the daily plan card on the candidate dashboard, English and Arabic. */
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { ApiError } from "@/services/client";
import { DailyPlan } from "../DailyPlan";

const mocks = vi.hoisted(() => ({ fetchDailyPlan: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchDailyPlan: mocks.fetchDailyPlan }));

// The shape of GET /analytics/daily-plan/ (apps/analytics/views_plan.py).
const base = { profile_ready: true, entitled: true, upgrade: null, plan: [] as unknown[] };
const line = (n: number, over: Record<string, unknown> = {}) => ({
  position: n, job_id: `u-${n}`, slug: `j-${n}`, title: `Backend Dev ${n}`, company: "Acme", location: "Cairo",
  day: "2026-12-21", score: 82.4, reasons: ["Strong location fit"], matched_skills: ["python", "django"],
  missing_skills: ["kafka"], can_apply_direct: true,
  cv: { id: "cv-1", title: "Backend CV", basis: "skills", skills: ["python", "django"] },
  ...over,
});
const upgrade = {
  code: "upgrade_required", reason: "not_included", feature: "daily_plan", limit: false, used: 0,
  upgrade_options: [{ plan: "individual-pro", name_en: "Pro", name_ar: "برو", value: true, prices: [] }],
};

function wrap(isAr = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><DailyPlan isAr={isAr} /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Your plan for today", () => {
  beforeEach(() => {
    mocks.fetchDailyPlan.mockReset();
  });

  it("renders nothing while the switch is off (403 feature_disabled)", async () => {
    let rejected = false;
    mocks.fetchDailyPlan.mockImplementation(async () => {
      rejected = true;
      throw new ApiError("off", 403);
    });
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(rejected).toBe(true);
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows each job with its reasons, matched skills, the CV to send and a link to the job", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, plan: [line(1)] });
    wrap();
    expect(await screen.findByText("Your plan for today")).toBeInTheDocument();
    const item = screen.getByTestId("plan-item");
    expect(within(item).getByText("Job 1")).toBeInTheDocument();
    expect(within(item).getByRole("link", { name: "Backend Dev 1" })).toHaveAttribute("href", "/app/jobs/j-1");
    expect(within(item).getByText("82% match")).toBeInTheDocument();
    expect(within(item).getByText("Strong location fit")).toBeInTheDocument();
    expect(within(item).getByText("python")).toBeInTheDocument();
    expect(within(item).getByTestId("plan-cv")).toHaveTextContent("CV to send: Backend CV");
    expect(within(item).getByTestId("plan-cv")).toHaveTextContent("Lists: python, django");
    expect(within(item).getByRole("link", { name: "Open job and apply" })).toHaveAttribute("href", "/app/jobs/j-1");
  });

  it("never links straight to the employer: the only apply route is the job page", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, plan: [line(1), line(2), line(3)] });
    wrap();
    await screen.findByText("Your plan for today");
    const hrefs = screen.getAllByRole("link").map((a) => a.getAttribute("href") ?? "");
    expect(hrefs.every((h) => h.startsWith("/"))).toBe(true);
    expect(screen.getAllByTestId("plan-item")).toHaveLength(3);
  });

  it("says so when no CV lists the skills, and when there is no CV at all", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({
      ...base,
      plan: [line(1, { cv: { id: "cv-2", title: "Sales CV", basis: "latest", skills: [] } }), line(2, { cv: null })],
    });
    wrap();
    await screen.findByText("Your plan for today");
    expect(screen.getByTestId("plan-cv")).toHaveTextContent("None of your CVs lists the skills this job asks for");
    const none = screen.getByTestId("plan-cv-none");
    expect(none).toHaveTextContent("You have no CV yet.");
    expect(within(none).getByRole("link", { name: "Build a CV" })).toHaveAttribute("href", "/app/resume");
  });

  it("never lists a line without a direct apply link", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, plan: [line(1, { can_apply_direct: false })] });
    wrap();
    expect(await screen.findByText(/No plan today/)).toBeInTheDocument();
    expect(screen.queryByText("Backend Dev 1")).toBeNull();
  });

  it("asks for a profile when there are no skills yet", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, profile_ready: false });
    wrap();
    expect(await screen.findByText("Add your CV or skills to get a daily plan.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Complete profile" })).toHaveAttribute("href", "/app/profile");
  });

  it("offers the plans that include it when the user's plan does not", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, entitled: false, upgrade });
    wrap();
    expect(await screen.findByText("The daily plan is part of a paid plan.")).toBeInTheDocument();
    expect(screen.getByText("Available on: Pro")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/pricing");
  });

  it("shows a retry on a server error", async () => {
    mocks.fetchDailyPlan.mockRejectedValue(new ApiError("boom", 500));
    wrap();
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load your plan.");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("speaks Arabic with Arabic digits", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, plan: [line(2)] });
    wrap(true);
    expect(await screen.findByText("خطتك لليوم")).toBeInTheDocument();
    const item = screen.getByTestId("plan-item");
    expect(within(item).getByText("الوظيفة ٢")).toBeInTheDocument();
    expect(within(item).getByText("تطابق ٨٢%")).toBeInTheDocument();
    expect(within(item).getByTestId("plan-cv")).toHaveTextContent("السيرة الذاتية المقترحة: Backend CV");
    expect(within(item).getByTestId("plan-cv")).toHaveTextContent("تذكر: python، django");
    expect(within(item).getByRole("link", { name: "افتح الوظيفة وقدّم" })).toBeInTheDocument();
  });

  it("has no accessibility violations with a full plan", async () => {
    mocks.fetchDailyPlan.mockResolvedValue({ ...base, plan: [line(1), line(2), line(3, { cv: null })] });
    const { container } = wrap();
    await screen.findByText("Your plan for today");
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map((v) => v.id)).toEqual([]);
  });
});
