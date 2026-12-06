import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import { vi } from "vitest";

vi.mock("@/hooks/use-auth", () => ({
  useAuth: () => ({ user: { id: 1, name: "Test", email: "t@example.com" }, isAuthenticated: true, isLoading: false }),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

import Page from "../InterviewPractice";

describe("InterviewPractice (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { fetchJson: [] });
    await expectArabicHeading();
  });
});
