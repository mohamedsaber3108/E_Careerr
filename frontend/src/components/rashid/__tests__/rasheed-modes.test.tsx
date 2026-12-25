import { act, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import ar from "@/i18n/ar.json";
import en from "@/i18n/en.json";
import {
  EMPLOYER_MESSAGE_KEYS,
  MODE_SPECS,
  PRESENTATION_MODES,
  effectiveMode,
  employerMessageI18nKey,
  isEmployerPath,
  isRasheedMode,
  modeForPath,
  variantForPath,
} from "../rasheed-modes";
import { RasheedEmployerNote } from "../RasheedEmployerNote";
import { RasheedScene } from "../RasheedScene";
import { RasheedStage } from "../RasheedStage";
import { RasheedVariantSync } from "../RasheedVariantSync";
import { RasheedProvider, useRasheed, type RasheedController } from "../rasheed-state";

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("react-i18next", async (orig) => {
  const real = await orig<typeof import("react-i18next")>();
  const get = (o: any, path: string) => path.split(".").reduce((a, k) => a?.[k], o);
  return { ...real, useTranslation: () => ({ t: (k: string) => get(en, k) ?? k, i18n: { language: "en" } }) };
});
vi.mock("../Rasheed3DOrFallback", () => ({
  Rasheed3DOrFallback: ({ frame }: { frame?: string }) => <div data-testid="renderer" data-frame={frame} />,
}));

let ctl: RasheedController;
function Grab() {
  ctl = useRasheed();
  return null;
}

describe("presentation modes", () => {
  it("has the six modes of the brief, each with a spec", () => {
    expect([...PRESENTATION_MODES]).toEqual(["full", "compact", "floating", "tour", "voiceCoach", "reaction"]);
    for (const m of PRESENTATION_MODES) expect(MODE_SPECS[m]).toBeTruthy();
    expect(isRasheedMode("floating")).toBe(true);
    expect(isRasheedMode("huge")).toBe(false);
  });

  it("a voice mode shows as compact while voice is not available", () => {
    expect(effectiveMode("voiceCoach", false)).toBe("compact");
    expect(effectiveMode("voiceCoach", true)).toBe("voiceCoach");
    expect(effectiveMode("floating", false)).toBe("floating");
  });

  it("picks a mode for a page, compact by default", () => {
    expect(modeForPath("/")).toBe("full");
    expect(modeForPath("/app/onboarding/")).toBe("tour");
    expect(modeForPath("/app/interviews/123")).toBe("voiceCoach");
    expect(modeForPath("/app/jobs")).toBe("compact");
  });
});

describe("employer mode", () => {
  it("is the employer area only", () => {
    expect(isEmployerPath("/app/employer")).toBe(true);
    expect(isEmployerPath("/app/employer/talent")).toBe(true);
    expect(isEmployerPath("/employer/jobs")).toBe(true);
    expect(isEmployerPath("/app/employers-guide")).toBe(false);
    expect(isEmployerPath("/app/jobs")).toBe(false);
    expect(variantForPath("/app/employer/team")).toBe("employer");
    expect(variantForPath("/app/dashboard")).toBe("candidate");
  });

  it("every employer message exists in Arabic and English and says that a person decides", () => {
    for (const key of EMPLOYER_MESSAGE_KEYS) {
      const path = employerMessageI18nKey(key).split(".")[1];
      const enText = (en as any).rashidEmployer[path] as string;
      const arText = (ar as any).rashidEmployer[path] as string;
      expect(enText).toBeTruthy();
      expect(arText).toBeTruthy();
      expect(enText.toLowerCase()).toMatch(/a person (on your team )?decides/);
      expect(arText).toContain("شخص");
    }
  });

  it("no employer message makes or suggests a decision about a person", () => {
    for (const key of EMPLOYER_MESSAGE_KEYS) {
      const text = (en as any).rashidEmployer[key] as string;
      expect(text).not.toMatch(/\b(hire|reject|best candidate|you should (hire|pick|choose))\b/i);
    }
  });

  it("the note shows the message", () => {
    render(<RasheedEmployerNote messageKey="ranking_note" />);
    expect(screen.getByTestId("rasheed-employer-note").textContent).toContain("A person decides who moves forward");
  });

  it("the outfit follows the area: blazer in the employer area, none elsewhere", () => {
    const { unmount } = render(
      <RasheedProvider>
        <Grab />
        <MemoryRouter initialEntries={["/app/employer/talent"]}>
          <RasheedVariantSync />
        </MemoryRouter>
        <RasheedScene />
      </RasheedProvider>,
    );
    expect(ctl.variant).toBe("employer");
    expect(screen.getByTestId("rasheed-blazer")).toBeTruthy();
    unmount();
    render(
      <RasheedProvider>
        <Grab />
        <MemoryRouter initialEntries={["/app/jobs"]}>
          <RasheedVariantSync />
        </MemoryRouter>
        <RasheedScene />
      </RasheedProvider>,
    );
    expect(ctl.variant).toBe("candidate");
    expect(screen.queryByTestId("rasheed-blazer")).toBeNull();
  });

  it("ignores an unknown variant name", () => {
    render(<RasheedProvider><Grab /></RasheedProvider>);
    act(() => ctl.setVariant("pirate" as never));
    expect(ctl.variant).toBe("candidate");
  });
});

describe("RasheedStage: one runtime for every mode", () => {
  it("two stages show the same message because they share one controller", () => {
    render(
      <RasheedProvider>
        <Grab />
        <RasheedStage mode="compact" />
        <RasheedStage mode="floating" />
      </RasheedProvider>,
    );
    act(() => ctl.say("Hello from one runtime"));
    const captions = screen.getAllByTestId("rasheed-caption");
    expect(captions).toHaveLength(2);
    expect(captions.every((c) => c.textContent === "Hello from one runtime")).toBe(true);
    const stages = screen.getAllByTestId("rasheed-stage");
    expect(stages.map((s) => s.getAttribute("data-mode"))).toEqual(["compact", "floating"]);
  });

  it("a reaction or tour stage renders nothing while there is nothing to show", () => {
    render(
      <RasheedProvider>
        <Grab />
        <RasheedStage mode="reaction" />
        <RasheedStage mode="tour" />
      </RasheedProvider>,
    );
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
    act(() => ctl.say("A short reaction"));
    expect(screen.getAllByTestId("rasheed-stage")).toHaveLength(2);
  });

  it("the caption is a polite live region", () => {
    render(<RasheedProvider><Grab /><RasheedStage mode="compact" /></RasheedProvider>);
    act(() => ctl.say("Hi"));
    const caption = screen.getByTestId("rasheed-caption");
    expect(caption.getAttribute("role")).toBe("status");
    expect(caption.getAttribute("aria-live")).toBe("polite");
  });

  it("a voice mode without voice renders as compact", () => {
    render(<RasheedProvider><RasheedStage mode="voiceCoach" /></RasheedProvider>);
    expect(screen.getByTestId("rasheed-stage").getAttribute("data-mode")).toBe("compact");
  });

  it("the tour stage has working controls that drive the tour", () => {
    render(<RasheedProvider><Grab /><RasheedStage mode="tour" /></RasheedProvider>);
    act(() => {
      ctl.guide([
        { target: { left: 10, top: 10, width: 20, height: 20 }, message: "one" },
        { target: { left: 50, top: 50, width: 20, height: 20 }, message: "two" },
      ]);
    });
    expect(screen.getByTestId("rasheed-tour-controls").textContent).toContain("1 / 2");
    act(() => screen.getByText("Next").click());
    expect(screen.getByTestId("rasheed-caption").textContent).toBe("two");
    act(() => screen.getByText("Previous").click());
    expect(screen.getByTestId("rasheed-caption").textContent).toBe("one");
    act(() => screen.getByText("Stop the tour").click());
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
  });

  it("a floating stage draws nothing at rest, then sits in the companion's corner above it", () => {
    render(<RasheedProvider><Grab /><RasheedStage mode="floating" /></RasheedProvider>);
    expect(screen.queryByTestId("rasheed-stage")).toBeNull();
    act(() => ctl.say("Hi"));
    const cls = screen.getByTestId("rasheed-stage").className;
    expect(cls).toContain("bottom-28");
    expect(cls).toContain("end-4");
    expect(cls).not.toMatch(/\b(right|left)-\d/);
  });

  it("in Arabic the floating stage uses the start side, where the companion is", () => {
    document.documentElement.setAttribute("dir", "rtl");
    try {
      render(<RasheedProvider><Grab /><RasheedStage mode="floating" /></RasheedProvider>);
      act(() => ctl.say("مرحبا"));
      expect(screen.getByTestId("rasheed-stage").className).toContain("start-4");
    } finally {
      document.documentElement.removeAttribute("dir");
    }
  });
});
