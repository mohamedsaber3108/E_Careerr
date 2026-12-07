/**
 * PR 80 judge fix (product 1 and 2): the main switch and a role's active state both ask for a reason
 * and say what will happen, in English and Arabic.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  fetchFeatureFlags: vi.fn(),
  updateFeatureFlag: vi.fn(),
  listCustomRoles: vi.fn(),
  updateCustomRole: vi.fn(),
  listFlagOverrides: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/admin", () => ({
  fetchFeatureFlags: mocks.fetchFeatureFlags,
  updateFeatureFlag: mocks.updateFeatureFlag,
}));
vi.mock("@/services/adminPlane", () => ({
  listCustomRoles: mocks.listCustomRoles,
  updateCustomRole: mocks.updateCustomRole,
  listFlagOverrides: mocks.listFlagOverrides,
  setFlagOverride: vi.fn(),
  removeFlagOverride: vi.fn(),
  createCustomRole: vi.fn(),
  cloneCustomRole: vi.fn(),
  previewCustomRole: vi.fn(),
  permissionHolders: vi.fn(),
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SwitchesModule from "../modules/SwitchesModule";
import RolesModule from "../modules/RolesModule";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

describe("main switch", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.fetchFeatureFlags.mockResolvedValue([{ uuid: "u1", key: "rashid", label: "Rashid assistant", is_enabled: true }]);
    mocks.updateFeatureFlag.mockResolvedValue({});
  });

  it("does not change anything on the click: it opens a dialog that names the effect", async () => {
    wrap(<SwitchesModule />);
    fireEvent.click(await screen.findByRole("switch", { name: "rashid main switch" }));
    expect(await screen.findByText(/Turns "Rashid assistant" off for all users right now/)).toBeInTheDocument();
    expect(mocks.updateFeatureFlag).not.toHaveBeenCalled();
  });

  it("sends the reason with the change", async () => {
    wrap(<SwitchesModule />);
    fireEvent.click(await screen.findByRole("switch", { name: "rashid main switch" }));
    const confirm = await screen.findByRole("button", { name: "Turn off" });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "incident 42" } });
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(mocks.updateFeatureFlag).toHaveBeenCalledWith("u1", { is_enabled: false, reason: "incident 42" }));
  });

  it("cancel leaves the switch alone", async () => {
    wrap(<SwitchesModule />);
    fireEvent.click(await screen.findByRole("switch", { name: "rashid main switch" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    expect(mocks.updateFeatureFlag).not.toHaveBeenCalled();
  });

  it("names the effect in Arabic", async () => {
    mocks.lang = "ar";
    wrap(<SwitchesModule />);
    fireEvent.click(await screen.findByRole("switch", { name: "المفتاح الرئيسي: rashid" }));
    expect(await screen.findByText(/يوقف «Rashid assistant» لجميع المستخدمين فوراً/)).toBeInTheDocument();
  });
});

describe("role active state", () => {
  beforeEach(() => {
    mocks.lang = "en";
    mocks.listCustomRoles.mockResolvedValue({
      roles: [{ id: 5, key: "custom:5", name: "Finance desk", description: "", version: 1, is_template: false, active: true, permissions: ["finance.view"] }],
      permissions: [{ code: "finance.view", label: "See invoices", label_ar: "عرض الفواتير" }],
    });
    mocks.updateCustomRole.mockResolvedValue({});
  });

  it("deactivating asks for a reason and warns about the effect", async () => {
    wrap(<RolesModule />);
    fireEvent.click(await screen.findByRole("button", { name: "Deactivate" }));
    expect(await screen.findByText(/removes its permissions from everyone who holds it/)).toBeInTheDocument();
    expect(mocks.updateCustomRole).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "team left" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.updateCustomRole).toHaveBeenCalledWith(5, { active: false, reason: "team left" }));
  });
});
