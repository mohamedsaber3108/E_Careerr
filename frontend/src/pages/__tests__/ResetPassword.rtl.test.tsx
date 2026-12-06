import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import Page from "../ResetPassword";

describe("ResetPassword (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />);
    await expectArabicHeading();
  });
});
