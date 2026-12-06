import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading, expectFits375, setViewport, MOBILE_WIDTH } from "@/test/rtl";
import Page from "../CompanyProfile";

describe("CompanyProfile (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { path: "/companies/:id", route: "/companies/1" });
    await expectArabicHeading();
  });

  it("has no fixed width above 375px", async () => {
    setViewport(MOBILE_WIDTH);
    const { container } = renderRtl(<Page />, { path: "/companies/:id", route: "/companies/1" });
    await expectArabicHeading();
    expectFits375(container);
  });
});
