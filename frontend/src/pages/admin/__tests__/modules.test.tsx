/**
 * Spec 01: approvals, alerts and the reason dialog show real states (loading, empty, error,
 * permission denied) and send the reason the backend needs.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  listApprovals: vi.fn(),
  decideApproval: vi.fn(),
  listNotifications: vi.fn(),
  notificationAction: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminPlane", () => ({
  listApprovals: mocks.listApprovals,
  decideApproval: mocks.decideApproval,
  listNotifications: mocks.listNotifications,
  notificationAction: mocks.notificationAction,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import ApprovalsModule from "../modules/ApprovalsModule";
import NotificationsModule from "../modules/NotificationsModule";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const approval = {
  id: 7, action: "export.large", summary: "Export users: 5000 rows", risk: "high", status: "pending",
  requested_by: "alice@example.test", decided_by: "", decision_note: "",
  created_at: "2026-12-05T10:00:00Z", expires_at: "2026-12-07T10:00:00Z",
};

describe("ApprovalsModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
  });

  it("lists a pending request and sends approve with the reason", async () => {
    mocks.listApprovals.mockResolvedValue({ results: [approval] });
    mocks.decideApproval.mockResolvedValue({ ...approval, status: "executed" });
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("Export users: 5000 rows")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const reason = await screen.findByLabelText("Reason");
    const confirm = screen.getAllByRole("button", { name: "Approve" }).pop()!;
    expect(confirm).toBeDisabled(); // a reason of 3+ characters is required
    fireEvent.change(reason, { target: { value: "checked with legal" } });
    fireEvent.click(confirm);
    await waitFor(() => expect(mocks.decideApproval).toHaveBeenCalledWith(7, true, "checked with legal"));
  });

  it("shows an empty state", async () => {
    mocks.listApprovals.mockResolvedValue({ results: [] });
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("No requests.")).toBeInTheDocument();
  });

  it("shows permission denied for a 403", async () => {
    mocks.listApprovals.mockRejectedValue(new ApiError("nope", 403, {}));
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("You do not have permission for this page.")).toBeInTheDocument();
  });

  it("shows the Arabic empty state", async () => {
    mocks.lang = "ar";
    mocks.listApprovals.mockResolvedValue({ results: [] });
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("لا توجد طلبات.")).toBeInTheDocument();
  });
});

describe("NotificationsModule", () => {
  beforeEach(() => {
    mocks.listNotifications.mockReset();
    mocks.notificationAction.mockReset();
    mocks.lang = "en";
  });

  const note = {
    id: 3, category: "scraping", severity: "high", title: "Source failed: Acme", body: "timeout", status: "open",
    count: 4, last_seen: "2026-12-05T10:00:00Z", assignee: "", notes: [],
  };

  it("shows severity, repeat count and acknowledges", async () => {
    mocks.listNotifications.mockResolvedValue({ results: [note] });
    mocks.notificationAction.mockResolvedValue({ ...note, status: "acknowledged" });
    wrap(<NotificationsModule />);
    expect(await screen.findByText("Source failed: Acme")).toBeInTheDocument();
    expect(screen.getByText("×4")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
    await waitFor(() => expect(mocks.notificationAction).toHaveBeenCalledWith(3, { action: "ack" }));
  });

  it("surfaces a server error", async () => {
    mocks.listNotifications.mockRejectedValue(new ApiError("Server broke", 500, {}));
    wrap(<NotificationsModule />);
    expect(await screen.findByText("Server broke")).toBeInTheDocument();
  });
});

describe("ApprovalsModule: AI drafts", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
  });

  const draft = {
    id: 9, action: "job_summary.publish", summary: "AI job summary (en): Backend Engineer", risk: "low", status: "pending",
    requested_by: "", decided_by: "", decision_note: "", created_at: "2026-12-05T10:00:00Z", expires_at: "2026-12-19T10:00:00Z",
    ai_draft: true,
    preview: { kind: "text", title: "Backend Engineer", before: "You will build APIs.", after: "- Build APIs", model: "m-1" },
  };

  it("labels the draft, shows the source and the AI text, and approves with a reason", async () => {
    mocks.listApprovals.mockResolvedValue({ results: [draft] });
    mocks.decideApproval.mockResolvedValue({ ...draft, status: "executed" });
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("AI draft")).toBeInTheDocument();
    expect(screen.getByText("You will build APIs.")).toBeInTheDocument();
    expect(screen.getByText("- Build APIs")).toBeInTheDocument();
    expect(screen.getByText("AI feature", { exact: false })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "reads well" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" }).pop()!);
    await waitFor(() => expect(mocks.decideApproval).toHaveBeenCalledWith(9, true, "reads well"));
  });

  it("rejects a draft with a reason", async () => {
    mocks.listApprovals.mockResolvedValue({ results: [draft] });
    mocks.decideApproval.mockResolvedValue({ ...draft, status: "rejected" });
    wrap(<ApprovalsModule />);
    fireEvent.click(await screen.findByRole("button", { name: "Reject" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "inaccurate" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Reject" }).pop()!);
    await waitFor(() => expect(mocks.decideApproval).toHaveBeenCalledWith(9, false, "inaccurate"));
  });

  it("shows name pairs and the Arabic label", async () => {
    mocks.lang = "ar";
    mocks.listApprovals.mockResolvedValue({
      results: [{ ...draft, id: 10, action: "skills.translate_ar", preview: { kind: "pairs", pairs: [{ before: "Python", after: "بايثون" }] } }],
    });
    wrap(<ApprovalsModule />);
    expect(await screen.findByText("مسودة ذكاء اصطناعي")).toBeInTheDocument();
    expect(screen.getByText("بايثون")).toBeInTheDocument();
    expect(screen.getByText("Python")).toBeInTheDocument();
  });

  it("does not label other requests", async () => {
    mocks.listApprovals.mockResolvedValue({ results: [{ ...draft, id: 11, ai_draft: false, preview: null, requested_by: "alice@example.test" }] });
    wrap(<ApprovalsModule />);
    await screen.findByText("AI job summary (en): Backend Engineer");
    expect(screen.queryByText("AI draft")).toBeNull();
  });
});
