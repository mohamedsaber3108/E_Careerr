/** Customer pages for promotions: trial start button and the referral panel. Both hide when the server refuses. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const m = vi.hoisted(() => ({ offers: vi.fn(), start: vi.fn(), me: vi.fn(), claim: vi.fn(), session: true, lang: "en" }));
vi.mock("@/services/promotions", () => ({ getTrialOffers: m.offers, startTrial: m.start, getMyReferral: m.me, claimReferral: m.claim }));
vi.mock("@/services/client", async (orig) => ({ ...(await orig<typeof import("@/services/client")>()), hasSession: () => m.session }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import { TrialStartCard } from "../TrialStartCard";
import { ReferralPanel } from "../ReferralPanel";
import { ApiError } from "@/services/client";

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });
const wrap = (ui: React.ReactNode, path = "/") =>
  render(
    <I18nextProvider i18n={inst}>
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  );

const offer = { code: "PRO7", plan: "individual-pro", plan_name_en: "Pro", plan_name_ar: "برو", days: 7 };
const me = (extra = {}) => ({ enabled: true, code: "ABCD1234", reward_months: 1, both_sides: true, invited: 3, rewarded: 1,
  months_earned_this_year: 1, yearly_cap_months: 12, my_claim: null, ...extra });

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset?.());
  m.session = true; m.lang = "en"; inst.changeLanguage("en");
  Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
});

describe("TrialStartCard", () => {
  it("shows a start button for an eligible trial and starts it", async () => {
    m.offers.mockResolvedValue([offer]);
    m.start.mockResolvedValue({ plan: "individual-pro", ends_at: "x" });
    wrap(<TrialStartCard />);
    expect(await screen.findByText("Try Pro free for 7 days.")).toBeInTheDocument();
    expect(screen.getByText(/No card needed/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start free trial" }));
    await waitFor(() => expect(m.start).toHaveBeenCalledWith("PRO7"));
    expect(await screen.findByTestId("trial-started")).toHaveTextContent("Your trial has started.");
  });

  it("shows nothing when signed out, when promotions are off, or when no trial fits", async () => {
    m.session = false;
    const a = wrap(<TrialStartCard />);
    expect(a.container.textContent).toBe("");
    expect(m.offers).not.toHaveBeenCalled();
    a.unmount();
    m.session = true;
    m.offers.mockRejectedValue(new Error("403"));
    const b = wrap(<TrialStartCard />);
    await waitFor(() => expect(m.offers).toHaveBeenCalled());
    expect(b.container.textContent).toBe("");
    b.unmount();
    m.offers.mockReset(); m.offers.mockResolvedValue([]);
    const c = wrap(<TrialStartCard />);
    await waitFor(() => expect(m.offers).toHaveBeenCalled());
    expect(c.container.textContent).toBe("");
  });

  it("says so when the server refuses the start, and uses the Arabic plan name", async () => {
    m.lang = "ar"; inst.changeLanguage("ar");
    m.offers.mockResolvedValue([offer]);
    m.start.mockRejectedValue(new Error("no"));
    wrap(<TrialStartCard />);
    expect(await screen.findByText("جرّب باقة برو مجانًا لمدة 7 يومًا.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "ابدأ التجربة المجانية" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذّر بدء التجربة.");
  });
});

describe("ReferralPanel", () => {
  it("shows my code and link, counts, and copies", async () => {
    m.me.mockResolvedValue(me());
    wrap(<ReferralPanel />);
    expect(await screen.findByTestId("ref-code")).toHaveTextContent("ABCD1234");
    expect(screen.getByTestId("ref-stats").textContent).toMatch(/Invited3/);
    expect(screen.getByTestId("ref-stats").textContent).toMatch(/1 \/ 12/);
    expect(screen.getByText(/You and your friend each get 1 month/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Copy link" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalledWith(expect.stringMatching(/\/login\?ref=ABCD1234$/)));
    expect(await screen.findByRole("status")).toHaveTextContent("Copied.");
  });

  it("share uses the system sheet when there is one, else copies the link", async () => {
    m.me.mockResolvedValue(me());
    const share = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { share });
    wrap(<ReferralPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Share" }));
    await waitFor(() => expect(share).toHaveBeenCalledWith(expect.objectContaining({ url: expect.stringContaining("ref=ABCD1234") })));
    delete (navigator as any).share;
    fireEvent.click(screen.getByRole("button", { name: "Share" }));
    await waitFor(() => expect(navigator.clipboard.writeText).toHaveBeenCalled());
  });

  it("is hidden when the program is off or the switch refuses", async () => {
    m.me.mockResolvedValue({ enabled: false });
    const a = wrap(<ReferralPanel />);
    await waitFor(() => expect(m.me).toHaveBeenCalled());
    expect(a.container.textContent).toBe("");
    a.unmount();
    m.me.mockReset(); m.me.mockRejectedValue(new ApiError("off", 403));
    const b = wrap(<ReferralPanel />);
    await waitFor(() => expect(m.me).toHaveBeenCalled());
    expect(b.container.textContent).toBe("");
  });

  it("claims a friend's code, prefilled from ?ref=, and shows the server reason on refusal", async () => {
    m.me.mockResolvedValue(me());
    m.claim.mockResolvedValueOnce({ claimed: true });
    wrap(<ReferralPanel />, "/app/referrals?ref=FRIEND99");
    const input = await screen.findByLabelText("Friend's code");
    expect(input).toHaveValue("FRIEND99");
    fireEvent.click(screen.getByRole("button", { name: "Use code" }));
    await waitFor(() => expect(m.claim).toHaveBeenCalledWith("FRIEND99"));
    expect(await screen.findByRole("status")).toHaveTextContent("Code saved.");
    m.claim.mockRejectedValueOnce(new ApiError("refused", 400, { errors: { reason: "self_referral" } }));
    fireEvent.click(screen.getByRole("button", { name: "Use code" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You cannot use your own code.");
  });

  it("shows my claim state instead of the box once I have claimed, in Arabic too", async () => {
    m.lang = "ar"; inst.changeLanguage("ar");
    m.me.mockResolvedValue(me({ my_claim: { status: "rewarded" } }));
    wrap(<ReferralPanel />);
    expect(await screen.findByText("تم صرف مكافأتك.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "استخدم الرمز" })).toBeNull();
    expect(screen.getByRole("button", { name: "شارك" })).toBeInTheDocument();
  });
});
