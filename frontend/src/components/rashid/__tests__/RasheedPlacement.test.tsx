/** Owner decision 2026-12-22: floating bubble on three pages, first-login tour on the dashboard, nothing when off. */
import { act, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";

const h = vi.hoisted(() => ({ maturity: "live" as string | null, authed: true }));
vi.mock("@/hooks/use-feature-maturity", () => ({ useFeatureMaturity: () => h.maturity }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: h.authed }) }));
vi.mock("react-i18next", () => {
  const get = (o: any, path: string) => path.split(".").reduce((a, k) => a?.[k], o);
  return { useTranslation: () => ({ t: (k: string) => get(en, k) ?? k }) };
});
vi.mock("../Rasheed3DOrFallback", () => ({ Rasheed3DOrFallback: () => <div data-testid="renderer" /> }));

import { publishReaction } from "@/lib/rashidReactions";
import { RASHEED_TOUR_SEEN_KEY, RasheedPlacement, shouldOfferTour } from "../RasheedPlacement";
import { RasheedProvider } from "../rasheed-state";

function Targets() {
  return (
    <div>
      <div data-rasheed="stats" />
      <a data-rasheed="browse" href="/app/jobs">Browse</a>
      <section data-rasheed="recommendations" />
    </div>
  );
}

const mount = (tour = true, withTargets = true) =>
  render(
    <RasheedProvider>
      {withTargets ? <Targets /> : null}
      <RasheedPlacement tour={tour} />
    </RasheedProvider>,
  );

let reactionId = 100;
const reaction = (message: string) => ({
  id: ++reactionId, state: "celebrating", expression: "proud", message_key: "k", message, params: {}, ttl: 8,
  celebration: false, theme: "",
});

/** The global test setup replaces localStorage with empty mocks; the tour needs a real one. */
function memoryStorage(): Storage {
  const m = new Map<string, string>();
  return {
    get length() { return m.size; },
    clear: () => m.clear(),
    getItem: (k: string) => (m.has(k) ? m.get(k)! : null),
    key: (i: number) => [...m.keys()][i] ?? null,
    removeItem: (k: string) => { m.delete(k); },
    setItem: (k: string, v: string) => { m.set(k, String(v)); },
  };
}

describe("RasheedPlacement", () => {
  beforeEach(() => {
    vi.stubGlobal("localStorage", memoryStorage());
    vi.useFakeTimers();
    h.maturity = "live";
    h.authed = true;
    localStorage.clear();
    sessionStorage.clear();
  });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("draws nothing for a signed-out visitor", () => {
    h.authed = false;
    mount(false);
    act(() => { publishReaction(reaction("hello")); });
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
  });

  it("draws nothing and starts nothing while rashid_assistant is off", () => {
    h.maturity = null;
    mount();
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBeNull();
  });

  it("shows a server reaction inside the floating bubble, then removes it", () => {
    mount(false);
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
    act(() => { publishReaction(reaction("Well done on your first save")); });
    expect(screen.getByTestId("rasheed-stage").getAttribute("data-mode")).toBe("floating");
    expect(screen.getByTestId("rasheed-caption").textContent).toBe("Well done on your first save");
    act(() => { vi.advanceTimersByTime(9000); });
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
  });

  it("shows the reaction as plain text, never as HTML", () => {
    mount(false);
    act(() => { publishReaction(reaction("<img src=x onerror=alert(1)>")); });
    expect(screen.getByTestId("rasheed-caption").querySelector("img")).toBeNull();
    expect(screen.getByTestId("rasheed-caption").textContent).toContain("<img");
  });

  it("starts the tour once on the dashboard and points at the first target", () => {
    mount();
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
    act(() => { vi.advanceTimersByTime(1300); });
    expect(screen.getByTestId("rasheed-stage").getAttribute("data-mode")).toBe("tour");
    expect(screen.getByTestId("rasheed-caption").textContent).toBe(en.rashidTour.stats);
    expect(screen.getByTestId("rasheed-tour-controls").textContent).toContain("1 / 3");
    expect(screen.getByTestId("rasheed-highlight")).toBeTruthy();
  });

  it("walks the three steps, and remembers the tour at the end", () => {
    mount();
    act(() => { vi.advanceTimersByTime(1300); });
    act(() => screen.getByText("Next").click());
    expect(screen.getByTestId("rasheed-caption").textContent).toBe(en.rashidTour.browse);
    act(() => screen.getByText("Next").click());
    expect(screen.getByTestId("rasheed-caption").textContent).toBe(en.rashidTour.recommendations);
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBeNull();
    act(() => screen.getByText("Next").click());
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBe("1");
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
  });

  it("stopping the tour remembers it, and it does not show again on the next visit", () => {
    const first = mount();
    act(() => { vi.advanceTimersByTime(1300); });
    act(() => screen.getByText("Stop the tour").click());
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBe("1");
    first.unmount();
    mount();
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
  });

  it("does not offer the tour on a page that did not ask for it", () => {
    mount(false);
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
  });

  it("does not offer the tour to someone who finished the site's own tour, or while it is pending", () => {
    localStorage.setItem("usam_tour_done", "true");
    expect(shouldOfferTour()).toBe(false);
    localStorage.clear();
    sessionStorage.setItem("usam_tour_pending", "1");
    expect(shouldOfferTour()).toBe(false);
    sessionStorage.clear();
    expect(shouldOfferTour()).toBe(true);
  });

  it("does not offer the tour to a visitor who is not signed in", () => {
    h.authed = false;
    mount();
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
  });

  it("steps aside when the site's own tour starts, and saves nothing", () => {
    mount();
    act(() => { window.dispatchEvent(new Event("usam:start-tour")); });
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBeNull();
  });

  it("starts nothing and saves nothing when the targets are not on the page", () => {
    mount(true, false);
    act(() => { vi.advanceTimersByTime(3000); });
    expect(screen.queryByTestId("rasheed-tour-controls")).toBeNull();
    expect(localStorage.getItem(RASHEED_TOUR_SEEN_KEY)).toBeNull();
  });

  it("has the three tour sentences in Arabic and English", () => {
    for (const k of ["stats", "browse", "recommendations"] as const) {
      expect((en as any).rashidTour[k]).toBeTruthy();
      expect((ar as any).rashidTour[k]).toBeTruthy();
    }
  });
});

describe("where the placement is mounted", () => {
  const read = (p: string) => readFileSync(join(__dirname, "..", "..", "..", "pages", p), "utf8");
  it.each(["Dashboard.tsx", "Jobs.tsx", "JobDetail.tsx"])("%s renders RasheedPlacement", (file) => {
    const src = read(file);
    expect(src).toContain('from "@/components/rashid/RasheedPlacement"');
    expect(src).toMatch(/<RasheedPlacement/);
  });
  it("only the dashboard offers the tour, and it carries the three targets", () => {
    expect(read("Dashboard.tsx")).toMatch(/<RasheedPlacement tour \/>/);
    expect(read("Jobs.tsx")).not.toMatch(/<RasheedPlacement tour/);
    expect(read("JobDetail.tsx")).not.toMatch(/<RasheedPlacement tour/);
    for (const key of ["stats", "browse", "recommendations"]) expect(read("Dashboard.tsx")).toContain(`data-rasheed="${key}"`);
  });
});
