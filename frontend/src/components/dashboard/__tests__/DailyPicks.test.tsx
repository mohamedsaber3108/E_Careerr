import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";
import { DailyPicks } from "../DailyPicks";

const mocks = vi.hoisted(() => ({ fetchDailyPicks: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchDailyPicks: mocks.fetchDailyPicks }));

const base = { enabled: true, entitled: true, profile_ready: true, date: "2026-12-06", picks: [], upgrade: null };
const pick = { id: 1, slug: "j-1", title: "Backend Dev", company_name: "Acme", match_score: 82.4, matched_skills: ["python", "django"], missing_skills: [], pick_reason: "x" };

function wrap(isAr = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><DailyPicks isAr={isAr} /></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Today's picks", () => {
  beforeEach(() => mocks.fetchDailyPicks.mockReset());

  it("renders nothing while the switch is off", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, enabled: false, entitled: false });
    const { container } = wrap();
    await vi.waitFor(() => expect(mocks.fetchDailyPicks).toHaveBeenCalled());
    await vi.waitFor(() => expect(container).toBeEmptyDOMElement());
  });

  it("shows picks with the matched skills", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, picks: [pick] });
    wrap();
    expect(await screen.findByText("Backend Dev")).toBeInTheDocument();
    expect(screen.getByText("82% match")).toBeInTheDocument();
    expect(screen.getByText("python")).toBeInTheDocument();
    expect(screen.getByText("django")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Backend Dev" })).toHaveAttribute("href", "/app/jobs/j-1");
  });

  it("shows an upgrade note with the plans the server named when the plan does not include it", async () => {
    mocks.fetchDailyPicks.mockResolvedValue({
      ...base, entitled: false,
      upgrade: { message: "no", options: [{ plan: "individual-pro", name_en: "Pro", name_ar: "برو" }] },
    });
    wrap();
    expect(await screen.findByText("Daily picks are part of a paid plan.")).toBeInTheDocument();
    expect(screen.getByText("Available on: Pro")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See plans" })).toHaveAttribute("href", "/pricing");
  });

  it("shows empty and profile-needed states", async () => {
    mocks.fetchDailyPicks.mockResolvedValue(base);
    const first = wrap();
    expect(await screen.findByText(/No picks today/)).toBeInTheDocument();
    first.unmount();
    mocks.fetchDailyPicks.mockResolvedValue({ ...base, profile_ready: false });
    wrap();
    expect(await screen.findByText("Add your CV or skills to get daily picks.")).toBeInTheDocument();
  });

  it("shows a retryable error", async () => {
    mocks.fetchDailyPicks.mockRejectedValueOnce(new Error("down"));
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
