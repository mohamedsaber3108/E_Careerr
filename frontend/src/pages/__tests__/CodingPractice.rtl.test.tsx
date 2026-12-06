import { describe, it, vi } from "vitest";
import { renderRtl, expectArabicHeading, expectFits375, setViewport, MOBILE_WIDTH } from "@/test/rtl";

// The page calls navigate("/login") during render when signed out. Under the
// catch-all test route that re-renders the same page forever, so sign in.
vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({ user: { id: 1, name: "Test", email: "t@example.com" }, isAuthenticated: true, isLoading: false }),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

import Page from "../CodingPractice";

describe("CodingPractice (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { fetchJson: [] });
    await expectArabicHeading();
  });

  it("has no fixed width above 375px", async () => {
    setViewport(MOBILE_WIDTH);
    const { container } = renderRtl(<Page />, { fetchJson: [] });
    await expectArabicHeading();
    expectFits375(container);
  });
});
