/** FE-10 review: with the real AnimatePresence (mode="wait"), focus lands on the NEW step title; Tab stays in; Escape respects others. */
import { describe, it, expect, vi, beforeAll, afterAll } from "vitest";
import { render, screen, fireEvent, act, waitFor } from "@testing-library/react";
import { MotionGlobalConfig } from "framer-motion";

vi.mock("react-router-dom", async (orig) => ({ ...(await orig<typeof import("react-router-dom")>()), useNavigate: () => vi.fn() }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/components/rashid/RasheedAvatar", () => ({ RasheedAvatar: () => <span /> }));

import { OnboardingTour } from "../OnboardingTour";

const startTour = () => act(() => { window.dispatchEvent(new CustomEvent("usam:start-tour")); });

describe("OnboardingTour focus with real AnimatePresence", () => {
  beforeAll(() => { MotionGlobalConfig.skipAnimations = true; });
  afterAll(() => { MotionGlobalConfig.skipAnimations = false; });

  it("puts focus on the new title after each step change", async () => {
    render(<OnboardingTour />);
    startTour();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { name: "Search for a job" })));
    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    const second = await screen.findByRole("heading", { name: "Open a job" });
    await waitFor(() => expect(document.activeElement).toBe(second));
    expect(screen.queryByRole("heading", { name: "Search for a job" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Back/ }));
    const first = await screen.findByRole("heading", { name: "Search for a job" });
    await waitFor(() => expect(document.activeElement).toBe(first));
  });

  it("is modal and keeps Tab inside the card", async () => {
    render(<><button>behind</button><OnboardingTour /></>);
    startTour();
    const dialog = await screen.findByRole("dialog", { name: "Search for a job" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    const end = screen.getByRole("button", { name: "End tour" });
    const next = screen.getByRole("button", { name: /Next/ });
    next.focus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(document.activeElement).toBe(end);
    end.focus();
    fireEvent.keyDown(dialog, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(next);
  });

  it("leaves Escape alone when another part of the page already handled it", async () => {
    render(<OnboardingTour />);
    startTour();
    await screen.findByRole("dialog");
    const ev = new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true });
    ev.preventDefault();
    act(() => { window.dispatchEvent(ev); });
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    act(() => { fireEvent.keyDown(window, { key: "Escape" }); });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});
