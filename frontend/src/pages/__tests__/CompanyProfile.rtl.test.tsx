import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import Page from "../CompanyProfile";

describe("CompanyProfile (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { path: "/companies/:id", route: "/companies/1" });
    await expectArabicHeading();
  });
});
