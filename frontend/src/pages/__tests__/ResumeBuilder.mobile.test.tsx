import { describe, it, expect, afterEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { renderRtl } from "@/test/rtl";
import Page from "../ResumeBuilder";

const originalWidth = window.innerWidth;

afterEach(() => {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: originalWidth });
});

describe("ResumeBuilder mobile layout", () => {
  it("below md the panels become edit / preview / templates tabs with no fixed 100vh", async () => {
    Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: 375 });
    const { container } = renderRtl(<Page />, { fetchJson: [] });
    await waitFor(() => expect(screen.getByRole("tab", { name: "تحرير" })).toBeTruthy());
    expect(screen.getByRole("tab", { name: "معاينة" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "القوالب" })).toBeTruthy();
    expect(container.querySelector('[class*="100vh"]')).toBeNull();
  });
});
