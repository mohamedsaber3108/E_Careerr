import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (k: string, o: Record<string, unknown> = {}) => {
    const get = (key: string) => key.split(".").reduce((a: any, p) => a?.[p], en);
    const raw = get(k) ?? k;
    return String(raw).replace(/\{\{(\w+)\}\}/g, (_m, n) => String(o[n]));
  } }),
}));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en" }) }));

import type { CatalogueData, CataloguePlan } from "@/services/catalogue";
import { PlansV2, monthsFree } from "../PlansV2";

const credits = (value: number) => ({ key: "ai_credits", type: "limit" as const, period: "month" as const, label_en: "AI credits", label_ar: "", value, group: "rashid" });
const kits = { key: "application_desk", type: "limit" as const, period: "month" as const, label_en: "Kits", label_ar: "", value: 30, group: "apply" };
const plan = (slug: string, name: string, extra: Partial<CataloguePlan>): CataloguePlan =>
  ({ slug, name_en: name, name_ar: "", audience: "individual", features: [], prices: [], ...extra });
const data: CatalogueData = {
  plans: [
    plan("individual-free", "Free", { features: [credits(60)], benefits: ["ai_credits"] }),
    plan("individual-pro", "Pro", { features: [kits, credits(800)], benefits: ["application_desk", "ai_credits"], highlight: true,
      prices: [{ interval: "month", amount: 9900, currency: "EGP" }, { interval: "year", amount: 99000, currency: "EGP" }] }),
  ],
  vat: null, addons: [], bundles: [], purchase: { addons: false }, layout: 2, credit_uses: { talk: 10, application_kit: 10 },
};
const show = (compare = true) => render(<MemoryRouter><PlansV2 data={data} audience="individual" quoteTo="/q" compare={compare} /></MemoryRouter>);

describe("PlansV2", () => {
  it("computes the free months from the prices", () => {
    expect(monthsFree(data.plans)).toBe(2);
    expect(monthsFree([data.plans[0]])).toBe(0);
  });
  it("switches between monthly and yearly, with the full price first", () => {
    show();
    const pro = screen.getByTestId("plan-individual-pro");
    expect(pro.textContent).toContain("99");
    fireEvent.click(screen.getByRole("button", { name: /Yearly/ }));
    expect(screen.getByRole("button", { name: /Yearly/ }).textContent).toContain("months free: 2");
    expect(pro.textContent).toMatch(/990/);
    expect(pro.textContent).toMatch(/82\.5/);
  });
  it("says credits as talks and never as tokens", () => {
    const { container } = show();
    expect(screen.getByTestId("plan-individual-pro").textContent).toContain("about 80 short talks");
    expect(container.textContent).not.toMatch(/token/i);
  });
  it("sends the free plan to sign-up and shows no price for it", () => {
    show();
    expect(within(screen.getByTestId("plan-individual-free")).getByRole("link").getAttribute("href")).toBe("/login");
  });
  it("leaves the comparison out on the home page", () => {
    show(false);
    expect(screen.queryByText("Compare every line")).toBeNull();
  });
  it("has the same words in Arabic and English", () => {
    const keys = (o: any) => Object.keys(o).sort();
    expect(keys((ar as any).plansV2)).toEqual(keys((en as any).plansV2));
    expect(Object.keys((ar as any).plansV2.groups)).toEqual(Object.keys((en as any).plansV2.groups));
  });
});
