import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({ fetchBoard: vi.fn(), update: vi.fn(), outcomes: vi.fn() }));
vi.mock("@/services/jobs", () => ({
  fetchTrackerBoard: mocks.fetchBoard,
  fetchTrackerOutcomes: mocks.outcomes,
  updateTrackerCard: mocks.update,
}));

import { TrackerBoard } from "../TrackerBoard";

const STAGES = ["saved", "opened", "applied", "interview", "offer", "closed"];
const CARD = { id: 5, stage: "opened", notes: "", reminder_at: null, stage_changed_at: "2026-12-09T10:00:00Z",
  job: { slug: "eng-1", title: "Backend Engineer", company_name: "Acme" } };

const wrap = (isAr = false) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><TrackerBoard isAr={isAr} /></MemoryRouter>
  </QueryClientProvider>);

describe("TrackerBoard", () => {
  beforeEach(() => {
    mocks.fetchBoard.mockReset();
    mocks.update.mockReset();
    mocks.outcomes.mockReset();
    mocks.outcomes.mockResolvedValue({ min_sample: 5, total: { applied: 0, responses: 0, rate: null }, by_cv: [], by_source: [] });
    mocks.update.mockResolvedValue(CARD);
    mocks.fetchBoard.mockResolvedValue({ stages: STAGES, cards: [CARD] });
  });

  it("puts the card in the Opened column, not Applied", async () => {
    wrap();
    const col = await screen.findByRole("region", { name: "Opened apply link" });
    expect(col.textContent).toContain("Backend Engineer");
    expect(screen.getByRole("region", { name: "Applied (confirmed by you)" }).textContent).not.toContain("Backend Engineer");
  });

  it("I applied sends stage applied", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "I applied" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalledWith(5, { stage: "applied" }));
  });

  it("the keyboard select moves the card and notes save", async () => {
    wrap();
    const sel = await screen.findByLabelText("Move Backend Engineer");
    fireEvent.change(sel, { target: { value: "interview" } });
    await waitFor(() => expect(mocks.update).toHaveBeenCalledWith(5, { stage: "interview" }));
    fireEvent.change(screen.getByLabelText("Notes"), { target: { value: "Call HR" } });
    fireEvent.click(screen.getByRole("button", { name: "Save notes" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalledWith(5, { notes: "Call HR" }));
  });

  it("reminder date is saved as an ISO time", async () => {
    wrap();
    await screen.findByText("Backend Engineer");
    fireEvent.change(screen.getByLabelText("Reminder date"), { target: { value: "2026-12-20" } });
    fireEvent.click(screen.getByRole("button", { name: "Save reminder" }));
    await waitFor(() => expect(mocks.update).toHaveBeenCalled());
    const arg = mocks.update.mock.calls.at(-1)![1];
    expect(new Date(arg.reminder_at).getFullYear()).toBe(2026);
  });

  it("renders Arabic strings", async () => {
    wrap(true);
    expect(await screen.findByRole("region", { name: "فتحت رابط التقديم" })).toBeTruthy();
  });

  it("hides the board on 403 (switch off) with no error alert", async () => {
    mocks.fetchBoard.mockRejectedValue(Object.assign(new Error("off"), { status: 403 }));
    wrap();
    await waitFor(() => expect(mocks.fetchBoard).toHaveBeenCalled());
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTestId("tracker-board")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("still shows the error for other failures", async () => {
    mocks.fetchBoard.mockRejectedValue(Object.assign(new Error("x"), { status: 500 }));
    wrap();
    expect(await screen.findByRole("alert")).toBeTruthy();
  });

  it("the job title is a router link, not a page-reloading anchor", async () => {
    wrap();
    const a = (await screen.findByText("Backend Engineer")).closest("a")!;
    expect(a.getAttribute("href")).toBe("/app/jobs/eng-1");
  });

  it("shows the empty state", async () => {
    mocks.fetchBoard.mockResolvedValue({ stages: STAGES, cards: [] });
    wrap();
    expect(await screen.findByText(/Nothing here yet/)).toBeTruthy();
  });
});
