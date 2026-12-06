import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import SecuritySummaryModule from "../modules/SecuritySummaryModule";
import { DrillsPanel, ScansPanel } from "../modules/ScansAndDrills";

const ops = vi.hoisted(() => ({
  listSecuritySummaries: vi.fn(), getSummaryRows: vi.fn(), getScans: vi.fn(), listDrills: vi.fn(), recordDrill: vi.fn(),
}));
vi.mock("@/services/adminOps", () => ops);
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("security console pieces", () => {
  it("lists summary rules and opens the rows behind one rule", async () => {
    ops.listSecuritySummaries.mockResolvedValue({ summaries: [{
      id: 1, created_at: "2026-12-06T10:00:00Z", severity: "high", window_start: "2026-12-06T04:00:00Z", window_end: "2026-12-06T10:00:00Z",
      rules: [{ rule: "mfa_lock", severity: "high", count: 2, lines: ["a@x.test: 2 lock(s)"] }] }] });
    ops.getSummaryRows.mockResolvedValue({ kind: "audit", rows: [{ id: 9, created_at: "2026-12-06T09:00:00Z", actor_email: "a@x.test", action: "mfa.locked", target: "", result: "denied", ip: "1.1.1.1", status_code: null }] });
    wrap(<SecuritySummaryModule />);
    fireEvent.click(await screen.findByText("mfa_lock"));
    await waitFor(() => expect(screen.getByText(/mfa.locked/)).toBeTruthy());
    expect(ops.getSummaryRows).toHaveBeenCalledWith(1, "mfa_lock");
  });

  it("shows scan counts and findings", async () => {
    ops.getScans.mockResolvedValue({ report_id: 1, reports: [{ id: 1, kind: "gitleaks", label: "ci", imported_at: "2026-12-06T10:00:00Z", total: 1, critical: 0, high: 1, moderate: 0, low: 0 }],
      findings: [{ severity: "high", identifier: "aws-access-token", location: "src/a.py:12", detail: "" }] });
    wrap(<ScansPanel />);
    expect(await screen.findByText("aws-access-token")).toBeTruthy();
    expect(screen.getByText("src/a.py:12", { exact: false })).toBeTruthy();
  });

  it("records a restore drill", async () => {
    ops.listDrills.mockResolvedValue({ drills: [] });
    ops.recordDrill.mockResolvedValue({});
    wrap(<DrillsPanel />);
    const record = await screen.findByText("Record");
    expect(record).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Drill date"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("Duration (minutes)"), { target: { value: "45" } });
    fireEvent.click(record);
    await waitFor(() => expect(ops.recordDrill).toHaveBeenCalledWith({ performed_on: "2026-12-01", duration_minutes: 45, result: "ok", notes: "" }));
  });
});
