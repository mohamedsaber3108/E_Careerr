import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading, expectFits375, setViewport, MOBILE_WIDTH } from "@/test/rtl";
import Page from "../employer/EmployerAnalytics";

describe("EmployerAnalytics (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { fetchFails: true });
    await expectArabicHeading();
  });

  it("has no fixed width above 375px", async () => {
    setViewport(MOBILE_WIDTH);
    const { container } = renderRtl(<Page />, { fetchFails: true });
    await expectArabicHeading();
    expectFits375(container);
  });
});
