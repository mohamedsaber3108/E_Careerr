import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { Footer } from "@/components/Footer";

const state = { auth: true, sw: true };
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: state.auth }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/hooks/use-public-switch", () => ({ usePublicSwitch: (k: string) => k === "issue_center" && state.sw }));
vi.mock("@/components/Logo", () => ({ Logo: () => null }));
vi.mock("@/components/legal/CookieConsentBanner", () => ({ openCookiePreferences: () => {} }));
vi.mock("@/components/ReportProblemDialog", () => ({ ReportProblemDialog: () => null }));

const show = () => render(<MemoryRouter><Footer /></MemoryRouter>);

describe("Footer report-a-problem button", () => {
  beforeEach(() => { state.auth = true; state.sw = true; });
  it("shows for a signed-in user when issue_center is on", () => {
    show();
    expect(screen.getByText("Report a problem")).toBeTruthy();
  });
  it("hides when issue_center is off", () => {
    state.sw = false;
    show();
    expect(screen.queryByText("Report a problem")).toBeNull();
  });
  it("hides for visitors", () => {
    state.auth = false;
    show();
    expect(screen.queryByText("Report a problem")).toBeNull();
  });
});
