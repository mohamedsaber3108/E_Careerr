import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import Page from "../employer/EmployerBilling";

describe("EmployerBilling (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />, { fetchFails: true });
    await expectArabicHeading();
  });
});
