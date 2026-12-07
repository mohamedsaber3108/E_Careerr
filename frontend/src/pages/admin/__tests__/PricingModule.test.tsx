/** Spec 07: the admin pricing module edits the matrix, proposes prices and grants, always with a reason. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({
  listPricingFeatures: vi.fn(), listPricingPlans: vi.fn(), saveMatrix: vi.fn(), proposePrice: vi.fn(),
  listPricingGrants: vi.fn(), createPricingGrant: vi.fn(), getPricingSettings: vi.fn(), setFeatureSwitch: vi.fn(), approveSuggestedValues: vi.fn(),
  lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminPricing", () => ({
  listPricingFeatures: m.listPricingFeatures, listPricingPlans: m.listPricingPlans, saveMatrix: m.saveMatrix,
  proposePrice: m.proposePrice, listPricingGrants: m.listPricingGrants, createPricingGrant: m.createPricingGrant,
  getPricingSettings: m.getPricingSettings, createPricingPlan: vi.fn(), patchPricingPlan: vi.fn(),
  revokePricingGrant: vi.fn(), savePricingSetting: vi.fn(), setFeatureSwitch: m.setFeatureSwitch, approveSuggestedValues: m.approveSuggestedValues,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }),
}));

import PricingModule from "../modules/PricingModule";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><PricingModule /></QueryClientProvider>);

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en";
  m.listPricingFeatures.mockResolvedValue({
    enforced: false,
    features: [
      { uuid: "f1", key: "cv_tailor", type: "limit", period: "month", audience: "individual", enum_values: [], label_en: "CV tailor", label_ar: "تخصيص السيرة", is_active: true },
      { uuid: "f2", key: "daily_picks", type: "bool", period: "none", audience: "individual", enum_values: [], label_en: "Daily picks", label_ar: "", is_active: true },
    ],
  });
  m.listPricingPlans.mockResolvedValue({
    plans: [{ uuid: "p1", slug: "individual-pro", name_en: "Pro", name_ar: "برو", audience: "individual", is_public: false,
      is_custom: false, company_id: null, is_active: true, features: { cv_tailor: 40, daily_picks: true }, prices: [] }],
  });
  m.saveMatrix.mockResolvedValue({ plan: "individual-pro" });
  m.proposePrice.mockResolvedValue({ price: {}, approval_id: 7 });
  m.listPricingGrants.mockResolvedValue({ grants: [] });
  m.createPricingGrant.mockResolvedValue({ status: "pending_approval", approval_id: 9 });
});

describe("PricingModule", () => {
  it("says plan limits are not enforced yet", async () => {
    wrap();
    expect(await screen.findByText(/not enforced yet/)).toBeInTheDocument();
  });

  it("saves only the changed matrix cells, with the reason", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Pro individual-pro/ }));
    fireEvent.change(await screen.findByLabelText("cv_tailor"), { target: { value: "60" } });
    fireEvent.click(screen.getByRole("button", { name: "Save 1 change(s)" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "launch tuning" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Save" }).at(-1)!);
    await waitFor(() => expect(m.saveMatrix).toHaveBeenCalledWith("p1", { cv_tailor: 60 }, "launch tuning"));
  });

  it("proposes a price in piastres and says a second person must approve", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Pro individual-pro/ }));
    fireEvent.change(await screen.findByLabelText("price in EGP"), { target: { value: "99" } });
    fireEvent.click(screen.getByRole("button", { name: "Propose new price" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "launch" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(m.proposePrice).toHaveBeenCalledWith("p1", { interval: "month", amount: 9900, grandfather_existing: true, reason: "launch" }));
    expect(await screen.findByText(/second staff member must approve/)).toBeInTheDocument();
  });

  it("a grant to everyone is shown as sent for approval", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("tab", { name: "Grants" }));
    fireEvent.change(await screen.findByLabelText("target type"), { target: { value: "all" } });
    fireEvent.change(screen.getByLabelText("feature"), { target: { value: "cv_tailor" } });
    fireEvent.change(screen.getByLabelText("amount"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Grant" }));
    expect(await screen.findByText(/needs a second approver/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "apology" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Grant" }).at(-1)!);
    await waitFor(() => expect(m.createPricingGrant).toHaveBeenCalled());
    expect(m.createPricingGrant.mock.calls[0][0]).toMatchObject({ target_type: "all", kind: "extra_limit", feature: "cv_tailor", payload: { amount: 5 }, reason: "apology" });
    expect(await screen.findByText("Sent for approval.")).toBeInTheDocument();
  });

  it("renders in Arabic", async () => {
    m.lang = "ar";
    wrap();
    expect(await screen.findByText("الباقات والصلاحيات")).toBeInTheDocument();
    expect(await screen.findByText(/غير مُفعَّلة بعد/)).toBeInTheDocument();
  });

  it("a grant to a segment picks the segment from a list and goes to approval", async () => {
    m.createPricingGrant.mockResolvedValue({ status: "pending_approval", approval_id: 3 });
    wrap();
    fireEvent.click(await screen.findByRole("tab", { name: "Grants" }));
    fireEvent.change(await screen.findByLabelText("target type"), { target: { value: "segment" } });
    expect(screen.queryByLabelText("target id")).toBeNull();
    const seg = screen.getByLabelText("segment") as HTMLSelectElement;
    expect([...seg.options].map((o) => o.value)).toEqual(["", "audience:candidate", "audience:employer", "plan:individual-pro"]);
    fireEvent.change(seg, { target: { value: "audience:employer" } });
    fireEvent.change(screen.getByLabelText("feature"), { target: { value: "cv_tailor" } });
    fireEvent.change(screen.getByLabelText("amount"), { target: { value: "2" } });
    fireEvent.click(screen.getByRole("button", { name: "Grant" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "promo week" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Grant" }).at(-1)!);
    await waitFor(() => expect(m.createPricingGrant.mock.calls[0][0]).toMatchObject({ target_type: "segment", target_id: "audience:employer" }));
  });

  it("each feature has a kill switch that asks for a reason", async () => {
    m.listPricingFeatures.mockResolvedValue({
      enforced: false,
      features: [
        { uuid: "f1", key: "cv_tailor", type: "limit", period: "month", audience: "individual", enum_values: [], label_en: "CV tailor", label_ar: "", is_active: true, switch_enabled: true },
        { uuid: "f2", key: "daily_picks", type: "bool", period: "none", audience: "individual", enum_values: [], label_en: "Daily picks", label_ar: "", is_active: true, switch_enabled: false },
      ],
    });
    m.setFeatureSwitch.mockResolvedValue({ key: "cv_tailor", enabled: false });
    wrap();
    fireEvent.click(await screen.findByRole("tab", { name: "Feature switches" }));
    expect(await screen.findByLabelText("switch cv_tailor")).toBeChecked();
    expect(screen.getByLabelText("switch daily_picks")).not.toBeChecked();
    fireEvent.click(screen.getByLabelText("switch cv_tailor"));
    expect(await screen.findByText(/stops working for everyone/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "incident 12" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(m.setFeatureSwitch).toHaveBeenCalledWith("f1", false, "incident 12"));
  });

  it("a price can start on a later date; the dialog says the old price stays until then", async () => {
    m.listPricingPlans.mockResolvedValue({ plans: [{ uuid: "p1", slug: "individual-pro", name_en: "Pro", name_ar: "برو", audience: "individual",
      is_public: false, is_custom: false, company_id: null, is_active: true, features: {},
      prices: [{ uuid: "x1", interval: "month", amount: 9900, currency: "EGP", version: 2, is_active: false, package: null, scheduled: true, valid_from: "2027-02-01T00:00:00Z" }] }] });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Pro individual-pro/ }));
    expect(await screen.findByText("approved, scheduled")).toBeInTheDocument();
    expect(screen.getByText(/starts /)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("price in EGP"), { target: { value: "120" } });
    fireEvent.change(screen.getByLabelText("effective from"), { target: { value: "2027-03-01T09:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Propose new price" }));
    expect(await screen.findByText(/stays until a second person approves and then until the date/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "price list 2027" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(m.proposePrice).toHaveBeenCalled());
    expect(m.proposePrice.mock.calls[0][1]).toMatchObject({ interval: "month", amount: 12000, reason: "price list 2027",
      effective_at: new Date("2027-03-01T09:00").toISOString() });
  });

  it("the owner can approve a plan's suggested values with a reason; the badge and button show only while some are pending", async () => {
    m.listPricingPlans.mockResolvedValue({ plans: [{ uuid: "p1", slug: "individual-pro", name_en: "Pro", name_ar: "برو", audience: "individual",
      is_public: false, is_custom: false, company_id: null, is_active: true, features: { cv_tailor: 40 },
      feature_sources: { cv_tailor: "suggested_pending_owner_approval", daily_picks: "admin" }, prices: [] }] });
    m.approveSuggestedValues.mockResolvedValue({ plan: "individual-pro", approved: 1, features: ["cv_tailor"] });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Pro individual-pro/ }));
    expect(await screen.findByText("1 suggested value(s) waiting for owner approval.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve suggested values" }));
    expect(await screen.findByText(/accepted as they are/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "owner ok" } });
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(m.approveSuggestedValues).toHaveBeenCalledWith("p1", "owner ok"));
  });

  it("shows no approve button when nothing is pending", async () => {
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: /Pro individual-pro/ }));
    await screen.findByText("Prices");
    expect(screen.queryByRole("button", { name: "Approve suggested values" })).toBeNull();
  });
});
