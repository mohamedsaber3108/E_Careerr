import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { I18nextProvider } from "react-i18next";
import i18n from "i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const m = vi.hoisted(() => ({ verifyReturn: vi.fn(), lang: "en" }));
vi.mock("@/services/hostedCheckout", () => ({ verifyReturn: m.verifyReturn, PENDING_ORDER_KEY: "usam.mpgs.order" }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import { PaymentResultView } from "../PaymentResultView";

const inst = i18n.createInstance();
inst.init({ lng: "en", resources: { en: { translation: en }, ar: { translation: ar } }, interpolation: { escapeValue: false } });

const wrap = (url: string, tries = 5) =>
  render(
    <I18nextProvider i18n={inst}>
      <MemoryRouter initialEntries={[url]}><PaymentResultView pollMs={5} maxTries={tries} /></MemoryRouter>
    </I18nextProvider>,
  );

beforeEach(() => {
  m.verifyReturn.mockReset();
  m.lang = "en"; inst.changeLanguage("en");
  sessionStorage.clear();
});

describe("PaymentResultView", () => {
  it("polls until the server says verified, passing the gateway's indicator", async () => {
    m.verifyReturn.mockResolvedValueOnce("pending").mockResolvedValueOnce("verified");
    wrap("/payment/result?order=C-ORD-1&resultIndicator=ind");
    expect(await screen.findByText("Payment confirmed")).toBeInTheDocument();
    expect(m.verifyReturn).toHaveBeenCalledTimes(2);
    expect(m.verifyReturn).toHaveBeenCalledWith("C-ORD-1", "ind");
    expect(screen.getByTestId("payment-result")).toHaveAttribute("data-state", "verified");
  });

  it("reads the order from the session when the URL has none", async () => {
    sessionStorage.setItem("usam.mpgs.order", "C-ORD-2");
    m.verifyReturn.mockResolvedValue("verified");
    wrap("/payment/result");
    await screen.findByText("Payment confirmed");
    expect(m.verifyReturn).toHaveBeenCalledWith("C-ORD-2", undefined);
  });

  it("shows failed and stops polling when the server says failed", async () => {
    m.verifyReturn.mockResolvedValue("failed");
    wrap("/payment/result?order=C-ORD-3");
    expect(await screen.findByText("Payment not completed")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(m.verifyReturn).toHaveBeenCalledTimes(1);
  });

  it("shows failed with no call when there is no order at all", async () => {
    wrap("/payment/result");
    expect(await screen.findByText("Payment not completed")).toBeInTheDocument();
    expect(m.verifyReturn).not.toHaveBeenCalled();
  });

  it("gives up after the maximum tries and never claims success", async () => {
    m.verifyReturn.mockResolvedValue("pending");
    wrap("/payment/result?order=C-ORD-4", 3);
    expect(await screen.findByText("Still waiting for the gateway")).toBeInTheDocument();
    expect(m.verifyReturn).toHaveBeenCalledTimes(3);
  });

  it("keeps polling through a gateway error (502)", async () => {
    m.verifyReturn.mockRejectedValueOnce({ status: 502 }).mockResolvedValueOnce("verified");
    wrap("/payment/result?order=C-ORD-5");
    expect(await screen.findByText("Payment confirmed")).toBeInTheDocument();
  });

  it("Arabic is right-to-left", async () => {
    m.lang = "ar"; inst.changeLanguage("ar");
    m.verifyReturn.mockResolvedValue("verified");
    wrap("/payment/result?order=C-ORD-6");
    await waitFor(() => expect(screen.getByText("تم تأكيد الدفع")).toBeInTheDocument());
    expect(screen.getByTestId("payment-result")).toHaveAttribute("dir", "rtl");
  });
});
