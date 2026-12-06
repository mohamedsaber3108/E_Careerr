import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listApprovals: vi.fn(),
  decideApproval: vi.fn(),
  bulkDecideApprovals: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminPlane", () => ({ listApprovals: mocks.listApprovals, decideApproval: mocks.decideApproval }));
vi.mock("@/services/adminApprovalsBulk", () => ({ BULK_MAX: 500, bulkDecideApprovals: mocks.bulkDecideApprovals }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import ApprovalsModule from "../modules/ApprovalsModule";

const draft = (id: number) => ({
  id, action: "job_summary.publish", summary: `AI job summary (en): Job ${id}`, risk: "low", status: "pending",
  requested_by: "", decided_by: "", decision_note: "", created_at: "2026-12-05T10:00:00Z", expires_at: "2026-12-19T10:00:00Z",
  ai_draft: true,
  preview: { kind: "text", title: `Job ${id}`, before: `Description ${id}`, after: `- Summary line ${id}\n- Second\n- Third\n- Fourth` },
});

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ApprovalsModule /></QueryClientProvider>);

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && (m as ReturnType<typeof vi.fn>).mockReset());
  mocks.lang = "en";
  mocks.listApprovals.mockResolvedValue({ results: [draft(1), draft(2), draft(3)], count: 40, page: 1, total_pages: 2 });
});

const chooseType = async () => {
  await screen.findByText("AI job summary (en): Job 1");
  fireEvent.change(screen.getByLabelText("Type"), { target: { value: "job_summary.publish" } });
  await screen.findByRole("button", { name: "Select this page" });
};

describe("approvals bulk actions", () => {
  it("asks the server for one type and offers bulk actions only for an AI-draft type", async () => {
    wrap();
    await screen.findByText("AI job summary (en): Job 1");
    expect(screen.queryByRole("button", { name: "Select this page" })).toBeNull(); // all types: no bulk
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "job_summary.publish" } });
    await waitFor(() => expect(mocks.listApprovals).toHaveBeenLastCalledWith("pending", expect.objectContaining({ action: "job_summary.publish" })));
    expect(await screen.findByRole("button", { name: "Select this page" })).toBeInTheDocument();
  });

  it("approves the selected items with one reason", async () => {
    mocks.bulkDecideApprovals.mockResolvedValue({ action: "job_summary.publish", requested: 2, decided: 2, refused: {} });
    wrap();
    await chooseType();
    fireEvent.click(screen.getByLabelText("Select AI job summary (en): Job 1"));
    fireEvent.click(screen.getByLabelText("Select AI job summary (en): Job 3"));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve selected" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "reviewed the batch" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" }).pop()!);
    await waitFor(() => expect(mocks.bulkDecideApprovals).toHaveBeenCalledWith("job_summary.publish", true, "reviewed the batch", { ids: [1, 3] }));
    expect(await screen.findByText("Decided 2 of 2.")).toBeInTheDocument();
  });

  it("rejects all pending of the type, capped, and reports refusals", async () => {
    mocks.bulkDecideApprovals.mockResolvedValue({ action: "job_summary.publish", requested: 40, decided: 38, refused: { already_decided: 2 } });
    wrap();
    await chooseType();
    fireEvent.click(screen.getByRole("button", { name: "Reject all pending (40)" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "not accurate" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Reject" }).pop()!);
    await waitFor(() => expect(mocks.bulkDecideApprovals).toHaveBeenCalledWith("job_summary.publish", false, "not accurate", { all_pending: true }));
    expect(await screen.findByText("Decided 38 of 40, 2 could not be decided.")).toBeInTheDocument();
  });

  it("shows the first lines with a way to open the full text", async () => {
    wrap();
    await chooseType();
    expect(screen.getAllByRole("button", { name: "Show full text" }).length).toBe(3);
    fireEvent.click(screen.getAllByRole("button", { name: "Show full text" })[0]);
    expect(screen.getByRole("button", { name: "Show first lines only" })).toBeInTheDocument();
  });

  it("is in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    await screen.findByText("AI job summary (en): Job 1");
    fireEvent.change(screen.getByLabelText("النوع"), { target: { value: "job_summary.publish" } });
    expect(await screen.findByRole("button", { name: "تحديد الصفحة" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "موافقة على كل المعلّق (40)" })).toBeInTheDocument();
  });
});
