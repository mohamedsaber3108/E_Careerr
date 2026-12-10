/**
 * FE-02: the first-visit dialog keeps its content and Skip reachable at 360/768/1280 px in
 * English and Arabic. Escape and Skip close it, Tab is trapped, focus returns to the element
 * that had it before the dialog opened, and the field step is optional.
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const theme = { lang: "en", dir: "ltr" };
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ ...theme, isAr: theme.lang === "ar" }),
}));

import { OnboardingFlow } from "../OnboardingFlow";

const originalWidth = window.innerWidth;
const WIDTHS = [360, 768, 1280];
const LANGS = [
  { lang: "en", dir: "ltr", skip: "Skip onboarding", next: "Next" },
  { lang: "ar", dir: "rtl", skip: "تخطي التعريف", next: "التالي" },
];

function setWidth(w: number) {
  Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: w });
  window.matchMedia = ((query: string) => ({
    matches: /max-width:\s*(\d+)px/.test(query) ? w <= Number(/max-width:\s*(\d+)px/.exec(query)![1]) : false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia;
}

function open(onComplete = vi.fn()) {
  render(
    <>
      <button data-testid="trigger">before</button>
      <OnboardingFlow onComplete={onComplete} />
    </>,
  );
  screen.getByTestId("trigger").focus();
  act(() => {
    vi.advanceTimersByTime(2000);
  });
  return onComplete;
}

describe("OnboardingFlow FE-02 completing without a field", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.useFakeTimers();
    theme.lang = "en";
    theme.dir = "ltr";
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("calls onComplete with an empty track and no error", async () => {
    const onComplete = open();
    // Review consumers (App.tsx stores the object as-is; Index.tsx skips the q param when
    // track is empty) rely on track being "" rather than undefined.
    const advance = async () => {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1000);
      });
    };
    fireEvent.click(screen.getByRole("button", { name: /^Next/ }));
    await advance();
    fireEvent.click(screen.getByRole("button", { name: "Remote" }));
    fireEvent.click(screen.getByRole("button", { name: /^Next/ }));
    await advance();
    fireEvent.click(screen.getByRole("button", { name: "Egypt" }));
    fireEvent.click(screen.getByRole("button", { name: /Show results/ }));
    expect(onComplete).toHaveBeenCalledTimes(1);
    expect(onComplete).toHaveBeenCalledWith({ track: "", mode: "remote", location: "egypt" });
  });
});

describe("OnboardingFlow FE-02 responsive behaviour", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(window, "innerWidth", { configurable: true, writable: true, value: originalWidth });
  });

  for (const w of WIDTHS) {
    for (const L of LANGS) {
      describe(`${w}px ${L.lang}`, () => {
        beforeEach(() => {
          setWidth(w);
          theme.lang = L.lang;
          theme.dir = L.dir;
        });

        it("shows the dialog with a pinned, visible Skip and a scrollable, bounded panel", () => {
          open();
          const dialog = screen.getByRole("dialog");
          expect(dialog.parentElement).toBe(document.body);
          // jsdom has no layout and framer-motion starts at opacity 0, so check presence only.
          expect(screen.getByRole("button", { name: L.skip })).toBeInTheDocument();
          // Skip lives in a sticky header so it stays reachable while the content scrolls.
          expect(screen.getByTestId("onboarding-header").className).toContain("sticky");
          expect(screen.getByTestId("onboarding-header").contains(screen.getByRole("button", { name: L.skip }))).toBe(true);
          const panel = dialog.querySelector<HTMLElement>(".overflow-y-auto")!;
          expect(panel.className).toContain("max-h-full");
          expect(dialog.className).toContain("env(safe-area-inset-top)");
          expect(dialog.className).toContain("env(safe-area-inset-bottom)");
          expect(panel.getAttribute("dir")).toBe(L.dir);
        });

        it("closes on Escape and returns focus to the trigger", () => {
          open();
          act(() => {
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
          });
          expect(localStorage.setItem).toHaveBeenCalledWith("usam_onboarding_complete", "true");
          expect(document.activeElement).toBe(screen.getByTestId("trigger"));
        });

        it("closes with the Skip button and returns focus", () => {
          open();
          fireEvent.click(screen.getByRole("button", { name: L.skip }));
          expect(localStorage.setItem).toHaveBeenCalledWith("usam_onboarding_complete", "true");
          expect(document.activeElement).toBe(screen.getByTestId("trigger"));
        });

        it("traps Tab inside the dialog", () => {
          open();
          const dialog = screen.getByRole("dialog");
          const items = Array.from(dialog.querySelectorAll<HTMLElement>("button:not([disabled])"));
          const last = items[items.length - 1];
          act(() => {
            last.focus();
            document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
          });
          expect(document.activeElement).toBe(items[0]);
        });

        it("lets the user pass the field step without choosing one", () => {
          open();
          const next = screen.getByRole("button", { name: new RegExp(L.next) });
          expect(next).not.toBeDisabled();
        });
      });
    }
  }
});
