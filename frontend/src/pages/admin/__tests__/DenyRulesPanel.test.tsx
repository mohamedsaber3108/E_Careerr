import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listDenies: vi.fn(),
  createDeny: vi.fn(),
  removeDeny: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminDenies", () => ({
  listDenies: mocks.listDenies, createDeny: mocks.createDeny, removeDeny: mocks.removeDeny,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import { DenyRulesPanel } from "../modules/DenyRulesPanel";

const perms = [{ code: "jobs.moderate", label: "Moderate jobs", label_ar: "إدارة الوظائف" }];
const row = {
  id: 4, user_id: 9, user_email: "mod@example.test", permission: "jobs.moderate", label: "Moderate jobs",
  label_ar: "إدارة الوظائف", reason: "access review", expires_at: null, created_by: "boss@example.test", created_at: "2026-12-01T00:00:00Z",
};

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DenyRulesPanel perms={perms} /></QueryClientProvider>);

beforeEach(() => {
  mocks.listDenies.mockReset();
  mocks.createDeny.mockReset();
  mocks.removeDeny.mockReset();
  mocks.lang = "en";
});

describe("DenyRulesPanel", () => {
  it("is hidden when the switch is off (list refused)", async () => {
    mocks.listDenies.mockRejectedValue(new Error("off"));
    const { container } = wrap();
    await waitFor(() => expect(mocks.listDenies).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("adds a deny with the reason", async () => {
    mocks.listDenies.mockResolvedValue({ results: [] });
    mocks.createDeny.mockResolvedValue(row);
    wrap();
    fireEvent.change(await screen.findByLabelText("User id"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Permission"), { target: { value: "jobs.moderate" } });
    fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "access review" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.createDeny).toHaveBeenCalledWith({ user_id: 9, permission: "jobs.moderate", reason: "access review" }));
  });

  it("removes a deny with the reason, in Arabic labels", async () => {
    mocks.lang = "ar";
    mocks.listDenies.mockResolvedValue({ results: [row] });
    mocks.removeDeny.mockResolvedValue({ deleted: true });
    wrap();
    expect(await screen.findByText("قواعد المنع")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "إزالة" }));
    fireEvent.change(await screen.findByLabelText("السبب"), { target: { value: "انتهت المراجعة" } });
    fireEvent.click(screen.getByRole("button", { name: "تأكيد" }));
    await waitFor(() => expect(mocks.removeDeny).toHaveBeenCalledWith(4, "انتهت المراجعة"));
  });
});
