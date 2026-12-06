import { describe, it } from "vitest";
import { renderRtl, expectArabicHeading } from "@/test/rtl";
import Page from "../CoverLetters";

describe("CoverLetters (ar/rtl)", () => {
  it("renders an Arabic heading with dir=rtl", async () => {
    renderRtl(<Page />);
    await expectArabicHeading();
  });
});
