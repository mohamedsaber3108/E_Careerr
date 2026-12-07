/** Plan limits cannot be switched on while values are only suggestions; a super admin can override with a reason. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({ fetchFeatureFlags: vi.fn(), updateFeatureFlag: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/admin", () => ({ fetchFeatureFlags: m.fetchFeatureFlags, updateFeatureFlag: m.updateFeatureFlag }));
vi.mock("@/services/adminPlane", () => ({ listFlagOverrides: vi.fn(), setFlagOverride: vi.fn(), removeFlagOverride: vi.fn() }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import SwitchesModule from "../modules/SwitchesModule";
import { ApiError } from "@/services/client";

const blockedBody = {
  success: false, message: "EN | AR",
  errors: { code: "unapproved_plan_values", message_en: "Plan limits cannot be switched on yet. Approve the values first.",
    message_ar: "لا يمكن تفعيل حدود الباقات الآن. اعتمد القيم أولاً.",
    plans: { "individual-pro": ["cover_letters", "career_brain"], "employer-free": ["semantic_search"] } },
};

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SwitchesModule /></QueryClientProvider>);

async function tryToTurnOn() {
  fireEvent.click(await screen.findByRole("switch", { name: "entitlements_enforced main switch" }));
  fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "launch day" } });
  fireEvent.click(screen.getByRole("button", { name: "Turn on" }));
}

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en";
  m.fetchFeatureFlags.mockResolvedValue([{ uuid: "u9", key: "entitlements_enforced", label: "Enforce plan limits", is_enabled: false }]);
});

describe("turning plan limits on", () => {
  it("shows the server's message and the plans that still have unapproved values", async () => {
    m.updateFeatureFlag.mockRejectedValue(new ApiError("EN | AR", 409, blockedBody));
    wrap();
    await tryToTurnOn();
    const box = await screen.findByTestId("enforcement-blocked");
    expect(box).toHaveTextContent("Plan limits cannot be switched on yet");
    expect(box).toHaveTextContent("individual-pro: cover_letters, career_brain");
    expect(box).toHaveTextContent("employer-free: semantic_search");
    expect(m.updateFeatureFlag).toHaveBeenCalledWith("u9", { is_enabled: true, reason: "launch day" });
  });

  it("shows the Arabic message in Arabic", async () => {
    m.lang = "ar";
    m.updateFeatureFlag.mockRejectedValue(new ApiError("EN | AR", 409, blockedBody));
    wrap();
    fireEvent.click(await screen.findByRole("switch", { name: "المفتاح الرئيسي: entitlements_enforced" }));
    fireEvent.change(await screen.findByLabelText("السبب"), { target: { value: "إطلاق" } });
    fireEvent.click(screen.getByRole("button", { name: "تشغيل" }));
    expect(await screen.findByTestId("enforcement-blocked")).toHaveTextContent("لا يمكن تفعيل حدود الباقات الآن");
  });

  it("a super admin can switch on anyway with a reason, which is sent as an override", async () => {
    m.updateFeatureFlag.mockRejectedValueOnce(new ApiError("EN | AR", 409, blockedBody)).mockResolvedValue({});
    wrap();
    await tryToTurnOn();
    fireEvent.click(await screen.findByRole("button", { name: "Switch on anyway (super admin)" }));
    await waitFor(() => expect(screen.getAllByLabelText("Reason").length).toBeGreaterThan(0));
    const reasons = screen.getAllByLabelText("Reason");
    fireEvent.change(reasons[reasons.length - 1], { target: { value: "owner approved by phone" } });
    fireEvent.click(await screen.findByRole("button", { name: "Switch on anyway" }));
    await waitFor(() => expect(m.updateFeatureFlag).toHaveBeenLastCalledWith(
      "u9", { is_enabled: true, reason: "owner approved by phone", override_unapproved: true }));
  });
});
