import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import Page from "../legal/PolicyPage";

describe("PolicyPage (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { path: "/legal/:slug", route: "/legal/privacy", fetchFails: true });
    await expectArabicHeading();
  });
});
