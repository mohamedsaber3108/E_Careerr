/** FE-10: one real tour, first search to first saved job; honest content; focus in and back; Escape; late start. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";

const m = vi.hoisted(() => ({ navigate: vi.fn(), lang: "en" }));
vi.mock("react-router-dom", async (orig) => ({ ...(await orig<typeof import("react-router-dom")>()), useNavigate: () => m.navigate }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/components/rashid/RasheedAvatar", () => ({ RasheedAvatar: () => <span /> }));
// jsdom never finishes exit animations, so let AnimatePresence swap cards at once.
vi.mock("framer-motion", async (orig) => ({
  ...(await orig<typeof import("framer-motion")>()),
  AnimatePresence: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

import { OnboardingTour, STEPS, TOUR_KEY, TOUR_PENDING_KEY } from "../OnboardingTour";

const startTour = () => act(() => { window.dispatchEvent(new CustomEvent("usam:start-tour")); });

describe("OnboardingTour", () => {
  beforeEach(() => {
    m.navigate.mockClear();
    m.lang = "en";
    vi.mocked(localStorage.setItem).mockClear();
    sessionStorage.clear();
  });

  it("walks from search to saved jobs on real routes", () => {
    expect(STEPS.map((s) => s.to)).toEqual(["/app/jobs", "/app/jobs", "/app/jobs", "/app/saved", "/app/profile"]);
    render(<OnboardingTour />);
    startTour();
    expect(m.navigate).toHaveBeenLastCalledWith("/app/jobs");
    expect(screen.getByRole("dialog", { name: "Search for a job" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(screen.getByRole("dialog", { name: "Save it for later" })).toBeInTheDocument();
    expect(m.navigate).toHaveBeenCalledTimes(1); // same page, no reload of the jobs route
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(m.navigate).toHaveBeenLastCalledWith("/app/saved");
    expect(screen.getByRole("dialog", { name: "Your saved jobs" })).toBeInTheDocument();
  });

  it("promises nothing that is switched off (no voice coach)", () => {
    const text = STEPS.map((s) => `${s.en.title} ${s.en.body} ${s.ar.title} ${s.ar.body}`).join(" ");
    expect(text).not.toMatch(/voice|صوت/i);
  });

  it("moves focus to the step title and returns it when the tour ends", () => {
    render(<><button>before</button><OnboardingTour /></>);
    const before = screen.getByRole("button", { name: "before" });
    before.focus();
    startTour();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Search for a job" }));
    fireEvent.click(screen.getByRole("button", { name: "Skip tour" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(before);
    expect(localStorage.setItem).toHaveBeenCalledWith(TOUR_KEY, "true");
  });

  it("ends on Escape", () => {
    render(<OnboardingTour />);
    startTour();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("starts on mount when the start event fired before the tour loaded", () => {
    sessionStorage.setItem(TOUR_PENDING_KEY, "1");
    render(<OnboardingTour />);
    expect(screen.getByRole("dialog", { name: "Search for a job" })).toBeInTheDocument();
    expect(sessionStorage.getItem(TOUR_PENDING_KEY)).toBeNull();
  });

  it("speaks Arabic", () => {
    m.lang = "ar";
    render(<OnboardingTour />);
    startTour();
    expect(screen.getByRole("dialog", { name: "ابحث عن وظيفة" })).toBeInTheDocument();
    expect(screen.getByText("الخطوة 1 من 5")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "إنهاء الجولة" })).toBeInTheDocument();
  });
});
