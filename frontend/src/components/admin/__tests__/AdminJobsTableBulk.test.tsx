import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({
  fetchJobs: vi.fn(),
  bulk: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/jobs", () => ({ fetchJobs: mocks.fetchJobs }));
vi.mock("@/services/admin", () => ({
  adminDeleteJob: vi.fn(), adminPublishJob: vi.fn(), adminArchiveJob: vi.fn(),
  adminBulkModerateJobs: mocks.bulk,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));
vi.mock("@/components/admin/AdminMotion", () => ({
  BulkActionsBar: ({ visible, children }: { visible: boolean; children: React.ReactNode }) => (visible ? <div>{children}</div> : null),
  AnimatedStatusBadge: ({ label }: { label: string }) => <span>{label}</span>,
}));

import { AdminJobsTable } from "../AdminJobsTable";

const job = (id: number) => ({
  id, uuid: `u${id}`, title: `Job ${id}`, slug: `job-${id}`, company_name: "Acme", source_name: "Src",
  status: "pending", posted_at: "2026-12-01",
});

beforeEach(() => {
  mocks.fetchJobs.mockReset();
  mocks.bulk.mockReset();
  mocks.lang = "en";
  mocks.fetchJobs.mockResolvedValue({ results: [job(7), job(9)] });
});

describe("AdminJobsTable bulk actions", () => {
  it("approves the selected jobs by id with the reason", async () => {
    mocks.bulk.mockResolvedValue({ action: "approve", updated: 1 });
    render(<MemoryRouter><AdminJobsTable /></MemoryRouter>);
    await screen.findByText("Job 7");
    fireEvent.click(screen.getAllByLabelText("Select row")[1]);
    fireEvent.click(screen.getByRole("button", { name: /Approve/ }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "looks fine" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.bulk).toHaveBeenCalledWith("approve", [9], "looks fine"));
  });

  it("rejects with the reject action", async () => {
    mocks.bulk.mockResolvedValue({ action: "reject", updated: 1 });
    render(<MemoryRouter><AdminJobsTable /></MemoryRouter>);
    await screen.findByText("Job 7");
    fireEvent.click(screen.getAllByLabelText("Select row")[0]);
    fireEvent.click(screen.getByRole("button", { name: /Reject/ }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "spam" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.bulk).toHaveBeenCalledWith("reject", [7], "spam"));
  });
});
