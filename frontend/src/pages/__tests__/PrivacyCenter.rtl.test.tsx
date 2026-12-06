import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading, expectFits375, setViewport, MOBILE_WIDTH } from "@/test/rtl";
import Page from "../PrivacyCenter";

describe("PrivacyCenter (ar/rtl)", () => {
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
