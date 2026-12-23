/** Spec 14 E3: "What works for you" on the application board, English and Arabic. */
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import axe from "axe-core";

const mocks = vi.hoisted(() => ({ outcomes: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchTrackerOutcomes: mocks.outcomes }));

import { TrackerOutcomes } from "../TrackerOutcomes";

const DATA = {
  min_sample: 5,
  total: { applied: 9, responses: 3, rate: 33 },
  by_cv: [
    { key: "cv-1", label: "Backend CV", applied: 6, responses: 3, rate: 50 },
    { key: "cv-2", label: "General CV", applied: 2, responses: 0, rate: null },
    { key: "", label: "", applied: 1, responses: 0, rate: null },
  ],
  by_source: [
    { key: "daily_plan", label: "daily_plan", applied: 5, responses: 2, rate: 40 },
    { key: "search", label: "search", applied: 4, responses: 1, rate: null },
  ],
};

function wrap(isAr = false) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <TrackerOutcomes isAr={isAr} />
    </QueryClientProvider>,
  );
}

describe("TrackerOutcomes", () => {
  beforeEach(() => {
    mocks.outcomes.mockReset();
  });

  it("shows nothing while loading and on an error", async () => {
    mocks.outcomes.mockRejectedValue(new Error("boom"));
    const { container } = wrap();
    await new Promise((r) => setTimeout(r, 40));
    expect(container).toBeEmptyDOMElement();
  });

  it("asks the candidate to mark a few applications when there are none", async () => {
    mocks.outcomes.mockResolvedValue({ ...DATA, total: { applied: 0, responses: 0, rate: null }, by_cv: [], by_source: [] });
    wrap();
    expect(await screen.findByTestId("outcomes-empty")).toHaveTextContent("Mark a few jobs as applied");
  });

  it("shows a rate only where enough applications are behind it", async () => {
    mocks.outcomes.mockResolvedValue(DATA);
    wrap();
    const panel = await screen.findByTestId("tracker-outcomes");
    expect(within(panel).getByText("What works for you")).toBeInTheDocument();
    const rates = within(panel).getAllByTestId("outcome-rate").map((n) => n.textContent);
    expect(rates).toEqual(["50%", "Not enough applications yet (at least 5 needed)", "Not enough applications yet (at least 5 needed)",
      "40%", "Not enough applications yet (at least 5 needed)"]);
    expect(within(panel).getByText("Backend CV")).toBeInTheDocument();
    expect(within(panel).getAllByText("Not recorded").length).toBe(1); // the application with no CV recorded
    expect(within(panel).getByText("Daily plan")).toBeInTheDocument(); // the source key shown by its name
  });

  it("is in Arabic with Arabic source names", async () => {
    mocks.outcomes.mockResolvedValue(DATA);
    wrap(true);
    const panel = await screen.findByTestId("tracker-outcomes");
    expect(within(panel).getByText("ما ينجح معك")).toBeInTheDocument();
    expect(within(panel).getByText("الخطة اليومية")).toBeInTheDocument();
    expect(within(panel).getByText("البحث عن وظائف")).toBeInTheDocument();
  });

  it("has no accessibility violations", async () => {
    mocks.outcomes.mockResolvedValue(DATA);
    const { container } = wrap();
    await screen.findByTestId("tracker-outcomes");
    expect((await axe.run(container)).violations).toEqual([]);
  });
});
