import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { ApiError } from "@/services/client";
import { DailyPicks } from "../DailyPicks";

const mocks = vi.hoisted(() => ({ fetchDailyPicks: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchDailyPicks: mocks.fetchDailyPicks }));

// The shape of GET /analytics/daily-picks/ (P10, 57b0697).
const base = { profile_ready: true, entitled: true, upgrade: null, picks: [] as unknown[] };
const pick = {
  job_id: "u-1", slug: "j-1", title: "Backend Dev", company: "Acme", location: "Cairo", day: "2026-12-06",
  score: 82.4, reasons: ["Strong location fit"], matched_skills: ["python", "django"], missing_skills: ["kafka"],
  can_apply_direct: true,
};
const upgrade = {
  code: "upgrade_required", reason: "not_included", feature: "daily_picks", limit: false, used: 0,
  upgrade_options: [{ plan: "individual-pro", name_en: "Pro", name_ar: "برو", value: true, prices: [] }],
};

function wrap(isAr = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><DailyPicks isAr={isAr} /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Today's picks", () => {
  beforeEach(() => {
    mocks.fetchDailyPicks.mockReset();
  });

  it("renders nothing while the switch is off (403 feature_disabled)", async () => {
    let rejected = false;
    mocks.fetchDailyPicks.mockImplementation(async () => {
      rejected = true;
      throw new ApiError("off", 403);
    });
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 50));
    expect(rejected).toBe(true);
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows picks with matched skill chips and reasons", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [pick] });
    wrap();
    expect(await screen.findByText("Backend Dev")).toBeInTheDocument();
    expect(screen.getByText("Jobs you can apply to directly, chosen for your skills.")).toBeInTheDocument();
    expect(screen.getByText("82% match")).toBeInTheDocument();
    expect(screen.getByText("Acme · Cairo")).toBeInTheDocument();
    expect(screen.getByText("Matches your skills")).toBeInTheDocument();
    expect(screen.getByText("python")).toBeInTheDocument();
    expect(screen.getByText("django")).toBeInTheDocument();
    expect(screen.getByText("Strong location fit")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Backend Dev" })).toHaveAttribute("href", "/app/jobs/j-1");
  });

  it("never lists a pick without a direct apply link", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [{ ...pick, can_apply_direct: false }] });
    wrap();
    expect(await screen.findByText(/No picks today/)).toBeInTheDocument();
    expect(screen.queryByText("Backend Dev")).toBeNull();
  });

  it("asks to complete the profile when profile_ready is false", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, profile_ready: false });
    wrap();
    expect(await screen.findByText("Add your CV or skills to get daily picks.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Complete profile" })).toHaveAttribute("href", "/app/profile");
  });

  it("shows an upgrade note with the plans from upgrade.upgrade_options", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, entitled: false, upgrade });
    wrap();
    expect(await screen.findByText("Daily picks are part of a paid plan.")).toBeInTheDocument();
    expect(screen.getByText("Available on: Pro")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/pricing");
  });

  it("names the plan in Arabic", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, entitled: false, upgrade });
    wrap(true);
    expect(await screen.findByText("متاحة في: برو")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    mocks.fetchDailyPicks.mockResolvedValue(base);
    wrap();
    expect(await screen.findByText(/No picks today/)).toBeInTheDocument();
  });

  it("shows a retryable error for other failures", async () => {
    mocks.fetchDailyPicks.mockRejectedValueOnce(new ApiError("down", 500));
    wrap();
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load today's picks.");
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [pick] });
    screen.getByRole("button", { name: "Try again" }).click();
    expect(await screen.findByText("Backend Dev")).toBeInTheDocument();
  });

  it.each([false, true])("has no axe violations (isAr=%s) and renders Arabic text", async (isAr) => {
    document.documentElement.dir = isAr ? "rtl" : "ltr";
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [pick] });
    const { container } = wrap(isAr);
    await screen.findByText("Backend Dev");
    if (isAr) expect(screen.getByText("ترشيحات اليوم")).toBeInTheDocument();
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => v.id)).toEqual([]);
  });

  it.each([false, true])("reserves the section with a labelled skeleton while loading (isAr=%s)", async (isAr) => {
    mocks.fetchDailyPicks.mockReturnValue(new Promise(() => {}));
    wrap(isAr);
    const sk = screen.getByTestId("daily-picks-skeleton");
    expect(sk).toHaveAttribute("aria-busy", "true");
    expect(sk).toHaveTextContent(isAr ? "جارٍ تحميل اختيارات اليوم" : "Loading today's picks");
    expect(sk.querySelectorAll(".animate-pulse").length).toBeGreaterThanOrEqual(4);
  });
});
