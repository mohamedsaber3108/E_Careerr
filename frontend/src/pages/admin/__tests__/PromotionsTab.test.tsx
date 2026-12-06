/** Spec 07 task 7: the promotions tab switches things on only through a reason, and says when a second approver is needed. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({
  listAdminCoupons: vi.fn(), createAdminCoupon: vi.fn(), patchAdminCoupon: vi.fn(), listAdminPromotions: vi.fn(),
  patchAdminPromotion: vi.fn(), listStudentRequests: vi.fn(), decideStudent: vi.fn(), getReferralProgram: vi.fn(),
  saveReferralProgram: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminPricing", () => ({
  listAdminCoupons: m.listAdminCoupons, createAdminCoupon: m.createAdminCoupon, patchAdminCoupon: m.patchAdminCoupon,
  listAdminPromotions: m.listAdminPromotions, patchAdminPromotion: m.patchAdminPromotion,
  listStudentRequests: m.listStudentRequests, decideStudent: m.decideStudent, getReferralProgram: m.getReferralProgram,
  saveReferralProgram: m.saveReferralProgram,
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import PromotionsTab from "../modules/PromotionsTab";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PromotionsTab /></QueryClientProvider>);

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en";
  m.listAdminCoupons.mockResolvedValue({ coupons: [{ uuid: "c1", code: "LAUNCH20", discount_type: "percent", value: 20, active: false, max_redemptions: 100, per_user_limit: 1, first_purchase_only: false, stackable: false, min_amount: 0, used: 3, audience: "", packages: [] }] });
  m.listAdminPromotions.mockResolvedValue({ promotions: [{ uuid: "p1", code: "PRO7", kind: "trial", value: 7, plan: "individual-pro", is_active: false, max_redemptions: 0, per_user_limit: 1, budget_cap: 0, spent_or_reserved: 0, used: 0, requires: "", audience: "" }] });
  m.listStudentRequests.mockResolvedValue({ verifications: [{ uuid: "s1", user: "stu@example.test", institution: "Cairo University", evidence_ref: "upload:1", status: "pending", created_at: "2026-12-01T00:00:00Z" }] });
  m.getReferralProgram.mockResolvedValue({ program: { enabled: false, reward_plan: "individual-pro", reward_months: 1, both_sides: true, yearly_cap_months: 12 } });
  m.patchAdminCoupon.mockResolvedValue({ status: "pending_approval", approval_id: 5 });
  m.decideStudent.mockResolvedValue({});
  m.saveReferralProgram.mockResolvedValue({ status: "pending_approval" });
  m.createAdminCoupon.mockResolvedValue({});
});

describe("PromotionsTab", () => {
  it("shows everything off and explains the second approver", async () => {
    wrap();
    expect(await screen.findByText("LAUNCH20")).toBeInTheDocument();
    expect(screen.getByText("PRO7")).toBeInTheDocument();
    expect(screen.getByText(/starts off/)).toBeInTheDocument();
    expect(screen.getByLabelText("coupon LAUNCH20")).not.toBeChecked();
  });

  it("switching a coupon on asks for a reason and reports it is sent for approval", async () => {
    wrap();
    fireEvent.click(await screen.findByLabelText("coupon LAUNCH20"));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "launch day" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(m.patchAdminCoupon).toHaveBeenCalledWith("c1", { active: true, reason: "launch day" }));
    expect(await screen.findByText("Sent for approval.")).toBeInTheDocument();
  });

  it("approves a student request with a reason", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "ID checked" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(m.decideStudent).toHaveBeenCalledWith("s1", true, "ID checked"));
  });

  it("creates a coupon in piastres-free form and sends the reason", async () => {
    wrap();
    fireEvent.change(await screen.findByLabelText("coupon code"), { target: { value: "WELCOME" } });
    fireEvent.change(screen.getByLabelText("coupon value"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Create coupon" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "new code" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(m.createAdminCoupon).toHaveBeenCalled());
    expect(m.createAdminCoupon.mock.calls[0][0]).toMatchObject({ code: "WELCOME", discount_type: "percent", value: 15, per_user_limit: 1, reason: "new code" });
  });

  it("renders in Arabic", async () => {
    m.lang = "ar";
    wrap();
    expect(await screen.findByText("الكوبونات")).toBeInTheDocument();
    expect(screen.getByText("برنامج الإحالة")).toBeInTheDocument();
  });
});
