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
