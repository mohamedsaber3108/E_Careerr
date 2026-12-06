import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { ApiError } from "@/services/client";
import { DailyPicks } from "../DailyPicks";

const mocks = vi.hoisted(() => ({ fetchDailyPicks: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchDailyPicks: mocks.fetchDailyPicks }));

const base = { entitled: true, picks: [] as unknown[] };
const pick = { job_id: "u-1", slug: "j-1", title: "Backend Dev", company: "Acme", location: "Cairo", score: 82.4, reasons: ["Matching skills: python, django"], day: "2026-12-06" };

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

  it("shows picks with their reasons", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [pick] });
    wrap();
    expect(await screen.findByText("Backend Dev")).toBeInTheDocument();
    expect(screen.getByText("82% match")).toBeInTheDocument();
    expect(screen.getByText("Acme · Cairo")).toBeInTheDocument();
    expect(screen.getByText("Matching skills: python, django")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Backend Dev" })).toHaveAttribute("href", "/app/jobs/j-1");
  });

  it("shows an upgrade note when the plan does not include it", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ entitled: false, picks: [] });
    wrap();
    expect(await screen.findByText("Daily picks are part of a paid plan.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/pricing");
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
});
