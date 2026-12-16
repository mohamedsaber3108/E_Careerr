/**
 * Spec 14 T7: the two thin route pages that had no test. Their content components have their own tests
 * (PaymentResultView.test.tsx, PromotionsUi.test.tsx); here we check each page mounts its component.
 */
import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div data-testid="shell">{children}</div> }));
vi.mock("@/components/billing/PaymentResultView", () => ({ PaymentResultView: () => <div>payment result view</div> }));
vi.mock("@/components/pricing/ReferralPanel", () => ({ ReferralPanel: () => <div>referral panel</div> }));

import PaymentResult from "../PaymentResult";
import Referrals from "../Referrals";

describe("thin route pages", () => {
  it("PaymentResult mounts the payment result inside the app shell", () => {
    render(<PaymentResult />);
    expect(screen.getByTestId("shell")).toContainElement(screen.getByText("payment result view"));
  });

  it("Referrals shows its title and the referral panel", () => {
    render(<Referrals />);
    expect(screen.getByRole("heading", { name: "promotionsUi.referralsTitle" })).toBeInTheDocument();
    expect(screen.getByText("referral panel")).toBeInTheDocument();
  });
});
