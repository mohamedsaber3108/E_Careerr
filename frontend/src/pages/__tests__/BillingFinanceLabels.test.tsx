import { describe, it, expect } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderRtl } from "@/test/rtl";
import ar from "@/i18n/ar.json";
import Billing from "../Billing";
import { VatLine } from "@/components/pricing/VatNote";
import { vatLabel } from "@/lib/vatLabel";

describe("vatLabel", () => {
  it("uses Arabic-Indic digits and the Arabic percent sign in ar", () => {
    expect(vatLabel(14, "ضريبة القيمة المضافة", true)).toBe("ضريبة القيمة المضافة (١٤٪)");
  });
  it("uses Latin digits in en and takes the rate from the argument", () => {
    expect(vatLabel(14, "VAT", false)).toBe("VAT (14%)");
    expect(vatLabel(5, "VAT", false)).toBe("VAT (5%)");
  });
});

describe("Billing finance labels (ar)", () => {
  it("shows the Arabic VAT label with the rate from the data", async () => {
    renderRtl(<VatLine audience="individual" vat={{ rate_percent: 14, display_mode: "inclusive", audience_override: { individual: "inclusive", employer: "inclusive" } }} />);
    expect(screen.getByTestId("vat-label").textContent).toBe("ضريبة القيمة المضافة (١٤٪)");
  });

  it("shows the Arabic order reference label in the transactions table", async () => {
    renderRtl(<Billing />, {
      fetchJson: [{ reference: "ORD-1", description: "x", amount: 10, currency: "EGP", status: "paid", created_at: "2026-01-01T00:00:00Z" }],
    });
    await waitFor(() => expect(screen.getByText(ar.financeLabels.order_reference)).toBeInTheDocument());
  });
});
