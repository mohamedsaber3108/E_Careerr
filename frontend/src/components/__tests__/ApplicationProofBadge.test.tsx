import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { ApplicationProofBadge, isConfirmedApplication } from "../ApplicationProofBadge";

describe("ApplicationProofBadge", () => {
  it("shows confirmed when the extension confirmed the application", () => {
    render(<ApplicationProofBadge responses={{ method: "apply_click_assisted", confirmed_by: "extension" }} isAr={false} />);
    expect(screen.getByTestId("application-proof").textContent).toBe("Confirmed on the employer site");
  });

  it("shows clicked, not confirmed otherwise", () => {
    render(<ApplicationProofBadge responses={{ method: "apply_click_external" }} isAr={false} />);
    expect(screen.getByTestId("application-proof").textContent).toBe("Clicked, not confirmed");
  });

  it("renders Arabic and tolerates missing data", () => {
    render(<ApplicationProofBadge responses={null} isAr />);
    expect(screen.getByTestId("application-proof").textContent).toBe("تم الضغط فقط، غير مؤكد");
    expect(isConfirmedApplication(undefined)).toBe(false);
  });
});
