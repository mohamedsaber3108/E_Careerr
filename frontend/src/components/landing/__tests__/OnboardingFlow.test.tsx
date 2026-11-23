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
    expect(localStorage.length).toBe(0);
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    // The exit animation runs on requestAnimationFrame, which fake timers do not drive,
    // so assert the close handler ran: it stores the "onboarding done" flag.
    expect(localStorage.length).toBe(1);
  });
});
