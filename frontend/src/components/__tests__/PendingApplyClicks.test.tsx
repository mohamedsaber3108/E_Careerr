import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ fetchPending: vi.fn(), answer: vi.fn() }));
vi.mock("@/services/jobs", () => ({
  fetchPendingApplyClicks: mocks.fetchPending,
  answerApplyFollowup: mocks.answer,
}));

import { PendingApplyClicks } from "../PendingApplyClicks";

const ROW = { click_id: 7, clicked_at: "2026-12-06T10:00:00Z", channel: "external",
  job: { slug: "eng-1", title: "Backend Engineer", company_name: "Acme" } };

const wrap = (isAr = false) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PendingApplyClicks isAr={isAr} />
  </QueryClientProvider>);

describe("PendingApplyClicks", () => {
  beforeEach(() => {
    mocks.fetchPending.mockReset();
    mocks.answer.mockReset();
    mocks.answer.mockResolvedValue({ outcome: "finished", application_recorded: true });
  });

  it("renders nothing when there is no unanswered click", async () => {
    mocks.fetchPending.mockResolvedValue([]);
    wrap();
    await waitFor(() => expect(mocks.fetchPending).toHaveBeenCalled());
    expect(screen.queryByTestId("pending-apply-clicks")).toBeNull();
  });

  it("Yes sends finished=true for that click", async () => {
    mocks.fetchPending.mockResolvedValue([ROW]);
    wrap();
    expect(await screen.findByText("Did you apply?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Yes, I applied" }));
    await waitFor(() => expect(mocks.answer).toHaveBeenCalledWith("eng-1", 7, true));
  });

  it("No sends finished=false", async () => {
    mocks.fetchPending.mockResolvedValue([ROW]);
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "No" }));
    await waitFor(() => expect(mocks.answer).toHaveBeenCalledWith("eng-1", 7, false));
  });

  it("shows Arabic text", async () => {
    mocks.fetchPending.mockResolvedValue([ROW]);
    wrap(true);
    expect(await screen.findByText("هل قدّمت؟")).toBeTruthy();
    expect(screen.getByRole("button", { name: "نعم، قدّمت" })).toBeTruthy();
  });

  it("shows an error when saving fails", async () => {
    mocks.fetchPending.mockResolvedValue([ROW]);
    mocks.answer.mockRejectedValue(new Error("x"));
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "No" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/could not save/i);
  });
});
