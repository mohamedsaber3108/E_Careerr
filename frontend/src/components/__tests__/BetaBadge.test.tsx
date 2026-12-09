import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import i18next from "i18next";
import { I18nextProvider, initReactI18next } from "react-i18next";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const apiRequest = vi.fn();
const state: { fail: boolean; value: unknown } = { fail: false, value: {} };
vi.mock("@/services/client", () => ({
  apiRequest: (...a: unknown[]) => {
    apiRequest(...a);
    return state.fail ? Promise.reject(new Error("down")) : Promise.resolve(state.value);
  },
}));

async function show(lng: "en" | "ar", feature = "rashid") {
  vi.resetModules();
  const { BetaBadge } = await import("@/components/BetaBadge");
  const inst = i18next.createInstance();
  await inst.use(initReactI18next).init({
    lng, fallbackLng: "en", resources: { en: { translation: en }, ar: { translation: ar } },
    react: { useSuspense: false },
  });
  return render(<I18nextProvider i18n={inst}><BetaBadge feature={feature} /></I18nextProvider>);
}

describe("BetaBadge", () => {
  beforeEach(() => { apiRequest.mockReset(); state.fail = false; });

  it("shows Beta in English for a beta feature", async () => {
    state.value = { rashid: "beta" };
    await show("en");
    await waitFor(() => expect(screen.getByTestId("beta-badge").textContent).toBe("Beta"));
  });

  it("shows the Arabic label", async () => {
    state.value = { rashid: "beta" };
    await show("ar");
    await waitFor(() => expect(screen.getByTestId("beta-badge").textContent).toBe("تجريبي"));
  });

  it("shows nothing for a live feature, an unknown feature or a failed call", async () => {
    state.value = { rashid: "live" };
    const a = await show("en");
    await waitFor(() => expect(apiRequest).toHaveBeenCalled());
    expect(screen.queryByTestId("beta-badge")).toBeNull();
    a.unmount();
    await show("en", "missing");
    await waitFor(() => expect(apiRequest).toHaveBeenCalled());
    expect(screen.queryByTestId("beta-badge")).toBeNull();
  });

  it("shows nothing when the call fails", async () => {
    state.fail = true;
    await show("en");
    await waitFor(() => expect(apiRequest).toHaveBeenCalled());
    expect(screen.queryByTestId("beta-badge")).toBeNull();
  });
});
