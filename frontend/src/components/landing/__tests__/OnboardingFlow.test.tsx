/**
 * Regression test for audit CAR-001: the first-visit dialog must render directly under
 * <body> (via a portal), so a transformed ancestor can never push it off-screen, and
 * Escape must close it.
 */
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: "en", dir: "ltr", isAr: false }),
}));

import { OnboardingFlow } from "../OnboardingFlow";

describe("OnboardingFlow", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  function openInsideTransformedParent() {
    render(
      <div data-testid="animated-section" style={{ transform: "translateY(0px)" }}>
        <OnboardingFlow onComplete={() => {}} />
      </div>,
    );
    act(() => {
      vi.advanceTimersByTime(2000);
    });
  }

  it("renders the dialog as a child of body, outside the transformed section", () => {
    openInsideTransformedParent();
    const dialog = screen.getByRole("dialog");
    expect(dialog.parentElement).toBe(document.body);
    expect(screen.getByTestId("animated-section").contains(dialog)).toBe(false);
  });

  it("closes on Escape and remembers the choice", () => {
    openInsideTransformedParent();
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    // localStorage is a vi.fn() mock in src/test/setup.ts; the close handler must store
    // the "onboarding done" flag so the dialog does not reappear on the next visit.
    expect(localStorage.setItem).toHaveBeenCalledWith("usam_onboarding_complete", "true");
  });

  it("has an accessible name and moves focus into the dialog", () => {
    openInsideTransformedParent();
    const dialog = screen.getByRole("dialog", { name: "What field interests you?" });
    expect(dialog.contains(document.activeElement)).toBe(true);
    expect(screen.getByRole("button", { name: "Skip onboarding" })).toBe(document.activeElement);
  });

  it("keeps Tab focus inside the dialog", () => {
    openInsideTransformedParent();
    const dialog = screen.getByRole("dialog");
    const buttons = Array.from(dialog.querySelectorAll<HTMLElement>("button:not([disabled])"));
    const last = buttons[buttons.length - 1];
    act(() => {
      last.focus();
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
    });
    expect(document.activeElement).toBe(buttons[0]);
    act(() => {
      buttons[0].focus();
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true }));
    });
    expect(document.activeElement).toBe(last);
  });
});
