import { act, render, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it } from "vitest";
import {
  defaultAnchor,
  gazeFromRects,
  mirrorX,
  nextGuideIndex,
  physicalSide,
  pointSide,
  prevGuideIndex,
  resolveTarget,
} from "../rasheed-attention";
import { RasheedProvider, useRasheed } from "../rasheed-state";

const SCALE = { w: 500, h: 400 };
const anchor = { left: 900, top: 700, width: 100, height: 100 }; // centre 950,750
const wrapper = ({ children }: { children: ReactNode }) => <RasheedProvider>{children}</RasheedProvider>;

afterEach(() => {
  document.documentElement.removeAttribute("dir");
  document.body.innerHTML = "";
});

describe("rasheed-attention geometry", () => {
  it("looks left and up at a target on the upper left", () => {
    const g = gazeFromRects(anchor, { left: 100, top: 100, width: 100, height: 100 }, SCALE);
    expect(g.x).toBe(-1);
    expect(g.y).toBe(1);
  });

  it("looks right and down at a target on the lower right, and clamps to 1", () => {
    const g = gazeFromRects({ left: 0, top: 0, width: 10, height: 10 }, { left: 5000, top: 5000, width: 10, height: 10 }, SCALE);
    expect(g).toEqual({ x: 1, y: -1 });
  });

  it("gives a small value for a near target", () => {
    const g = gazeFromRects(anchor, { left: 950, top: 700, width: 100, height: 100 }, SCALE);
    expect(g.x).toBeCloseTo(0.1, 2);
    expect(g.y).toBe(0);
  });

  it("points to the side of the screen the target is on", () => {
    expect(pointSide(anchor, { left: 10, top: 10, width: 10, height: 10 })).toBe("left");
    expect(pointSide(anchor, { left: 1500, top: 10, width: 10, height: 10 })).toBe("right");
  });
});

describe("RTL mirroring", () => {
  it("turns logical sides into physical sides", () => {
    expect(physicalSide("start", "ltr")).toBe("left");
    expect(physicalSide("end", "ltr")).toBe("right");
    expect(physicalSide("start", "rtl")).toBe("right");
    expect(physicalSide("end", "rtl")).toBe("left");
  });

  it("mirrors a logical x only in RTL", () => {
    expect(mirrorX(0.5, "ltr")).toBe(0.5);
    expect(mirrorX(0.5, "rtl")).toBe(-0.5);
  });

  it("puts the default anchor in the bottom inline-end corner", () => {
    window.innerWidth = 1000;
    window.innerHeight = 800;
    const ltr = defaultAnchor("ltr");
    const rtl = defaultAnchor("rtl");
    expect(ltr.left).toBeGreaterThan(500);
    expect(rtl.left).toBeLessThan(500);
    expect(ltr.top).toBe(rtl.top);
  });
});

describe("resolveTarget", () => {
  it("accepts a rectangle, an element and a selector", () => {
    document.body.innerHTML = '<button id="b">x</button>';
    expect(resolveTarget({ left: 1, top: 2, width: 3, height: 4 })).toEqual({ left: 1, top: 2, width: 3, height: 4 });
    expect(resolveTarget(document.getElementById("b")!)).not.toBeNull();
    expect(resolveTarget("#b")).not.toBeNull();
  });

  it("returns null for a missing target, a bad selector and an empty value", () => {
    expect(resolveTarget("#nope")).toBeNull();
    expect(resolveTarget("###")).toBeNull();
    expect(resolveTarget(null)).toBeNull();
    expect(resolveTarget({ left: NaN, top: 0, width: 1, height: 1 })).toBeNull();
  });
});

describe("tour indexes", () => {
  it("moves forward, ends after the last step, and never goes below 0", () => {
    expect(nextGuideIndex(0, 3)).toBe(1);
    expect(nextGuideIndex(2, 3)).toBeNull();
    expect(prevGuideIndex(0)).toBe(0);
    expect(prevGuideIndex(2)).toBe(1);
  });
});

describe("controller attention", () => {
  const rect = { left: 100, top: 100, width: 50, height: 50 };

  it("lookAt sets the gaze and returns false for a missing target", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.setAnchor({ left: 900, top: 700, width: 100, height: 100 }));
    let ok = false;
    act(() => { ok = result.current.lookAt(rect); });
    expect(ok).toBe(true);
    expect(result.current.gaze.x).toBeLessThan(0);
    expect(result.current.gaze.y).toBeGreaterThan(0);
    act(() => { ok = result.current.lookAt("#missing"); });
    expect(ok).toBe(false);
    expect(result.current.gaze.x).toBeLessThan(0);
  });

  it("pointAt plays the pointing state toward the target side and shows the message", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.setAnchor({ left: 900, top: 700, width: 100, height: 100 }));
    act(() => { result.current.pointAt(rect, "Here"); });
    expect(result.current.semantic).toBe("pointing");
    expect(result.current.attention.pointing).toBe("left");
    expect(result.current.message).toBe("Here");
  });

  it("pointAt does not interrupt speaking, but still looks at the target", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.setTalking(true));
    act(() => { result.current.pointAt(rect); });
    expect(result.current.semantic).toBe("speaking");
    expect(result.current.attention.lookingAt).toEqual(rect);
  });

  it("highlight draws a ring that is hidden from assistive tech and clears with clearAttention", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => { result.current.highlight(rect); });
    expect(result.current.attention.highlight).toEqual(rect);
    act(() => result.current.clearAttention());
    expect(result.current.attention.highlight).toBeNull();
    expect(result.current.gaze).toEqual({ x: 0, y: 0 });
  });

  it("renders the ring with aria-hidden and no pointer events", () => {
    function Probe() {
      const r = useRasheed();
      return <button onClick={() => r.highlight({ left: 10, top: 10, width: 20, height: 20 })}>go</button>;
    }
    const { getByText, getByTestId } = render(<RasheedProvider><Probe /></RasheedProvider>);
    act(() => getByText("go").click());
    const ring = getByTestId("rasheed-highlight");
    expect(ring.getAttribute("aria-hidden")).toBe("true");
    expect(ring.className).toContain("pointer-events-none");
    expect(ring.className).toContain("motion-safe:animate-pulse");
  });

  it("present shows the demonstrating state with a caption and an optional ring", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.present("Your fit", rect));
    expect(result.current.semantic).toBe("demonstrating");
    expect(result.current.message).toBe("Your fit");
    expect(result.current.attention.highlight).toEqual(rect);
    act(() => result.current.present("No target"));
    expect(result.current.message).toBe("No target");
  });

  it("guide walks the steps, skips a missing target, and ends after the last one", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    const steps = [
      { target: rect, message: "one" },
      { target: "#missing", message: "skipped" },
      { target: { left: 300, top: 300, width: 40, height: 40 }, message: "three", expression: "happy" },
    ];
    let ok = false;
    act(() => { ok = result.current.guide(steps); });
    expect(ok).toBe(true);
    expect(result.current.message).toBe("one");
    expect(result.current.attention.guide).toEqual({ index: 0, total: 3 });
    act(() => result.current.guideNext());
    expect(result.current.message).toBe("three");
    expect(result.current.attention.guide?.index).toBe(2);
    expect(result.current.expression).toBe("happy");
    act(() => result.current.guidePrev());
    expect(result.current.message).toBe("one");
    act(() => result.current.guideNext());
    act(() => result.current.guideNext());
    expect(result.current.attention.guide).toBeNull();
    expect(result.current.attention.highlight).toBeNull();
    expect(result.current.semantic).toBe("idle");
  });

  it("guide returns false when no step has a target, and guideStop clears a tour", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    let ok = true;
    act(() => { ok = result.current.guide([{ target: "#gone", message: "x" }]); });
    expect(ok).toBe(false);
    expect(result.current.attention.guide).toBeNull();
    act(() => { result.current.guide([{ target: rect, message: "a" }]); });
    act(() => result.current.guideStop());
    expect(result.current.attention.guide).toBeNull();
    expect(result.current.message).toBeNull();
  });

  it("the same tour data points to opposite screen sides in LTR and RTL when the anchor follows the direction", () => {
    window.innerWidth = 1000;
    window.innerHeight = 800;
    const target = { left: 450, top: 300, width: 50, height: 50 };
    const { result: ltr } = renderHook(() => useRasheed(), { wrapper });
    act(() => ltr.current.setAnchor(defaultAnchor("ltr")));
    act(() => { ltr.current.pointAt(target); });
    const { result: rtl } = renderHook(() => useRasheed(), { wrapper });
    act(() => rtl.current.setAnchor(defaultAnchor("rtl")));
    act(() => { rtl.current.pointAt(target); });
    expect(ltr.current.attention.pointing).toBe("left");
    expect(rtl.current.attention.pointing).toBe("right");
    expect(ltr.current.gaze.x).toBeLessThan(0);
    expect(rtl.current.gaze.x).toBeGreaterThan(0);
  });

  it("the no-provider controller is safe", () => {
    const { result } = renderHook(() => useRasheed());
    expect(result.current.pointAt(rect)).toBe(false);
    expect(result.current.guide([])).toBe(false);
    expect(result.current.attention.guide).toBeNull();
  });
});
