/** Spec 11 task 8: the Rive renderer writes the controller into the artist contract, and refuses a file that breaks it. */
import { act, render, waitFor } from "@testing-library/react";
import { useEffect, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { REQUIRED_INPUTS } from "../rasheed-rive-contract";
import { RasheedProvider, useRasheed, type RasheedController } from "../rasheed-state";

const kinds: Record<string, number> = { number: 56, boolean: 59, trigger: 58 };
const h = vi.hoisted(() => ({
  rive: null as unknown,
  setWasmUrl: vi.fn(),
  setFallback: vi.fn(),
  setThreads: vi.fn(),
  dir: "ltr" as "ltr" | "rtl",
}));

vi.mock("@rive-app/react-canvas", () => ({
  RuntimeLoader: { setWasmUrl: h.setWasmUrl, setWasmFallbackUrl: h.setFallback, setWasmThreadsUrl: h.setThreads },
  useRive: () => ({ rive: h.rive, RiveComponent: () => <canvas data-testid="rive-canvas" /> }),
}));
vi.mock("@rive-app/canvas/rive.wasm?url", () => ({ default: "/assets/rive-abc123.wasm" }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ dir: h.dir, lang: h.dir === "rtl" ? "ar" : "en" }) }));

import { RasheedRive } from "../RasheedRive";

type Input = { name: string; type: number; value: number | boolean; fire: ReturnType<typeof vi.fn> };

function fakeRive(overrides: { artboards?: string[]; drop?: string[] } = {}) {
  const inputs: Input[] = Object.entries(REQUIRED_INPUTS)
    .filter(([name]) => !(overrides.drop ?? []).includes(name))
    .map(([name, kind]) => ({ name, type: kinds[kind], value: kind === "boolean" ? false : 0, fire: vi.fn() }));
  const rive = {
    inputs,
    pause: vi.fn(),
    stateMachineInputs: vi.fn(() => inputs),
    contents: { artboards: (overrides.artboards ?? ["Rasheed"]).map((name) => ({ name, stateMachines: [{ name: "Rasheed" }] })) },
  };
  h.rive = rive;
  return rive;
}

let controller: RasheedController;
function Probe({ children }: { children?: ReactNode }) {
  const c = useRasheed();
  useEffect(() => {
    controller = c;
  });
  return <>{children}</>;
}

const mount = (onInvalid?: (p: string[]) => void) =>
  render(
    <RasheedProvider>
      <Probe>
        <RasheedRive onInvalid={onInvalid} />
      </Probe>
    </RasheedProvider>,
  );

const value = (rive: ReturnType<typeof fakeRive>, name: string) => rive.inputs.find((i) => i.name === name)!.value;

describe("RasheedRive", () => {
  beforeEach(() => {
    h.dir = "ltr";
    h.rive = null;
    window.matchMedia = vi.fn().mockReturnValue({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }) as never;
  });

  it("serves the runtime's WASM from our own build, never from a public address", () => {
    fakeRive();
    mount();
    expect(h.setWasmUrl).toHaveBeenCalledWith("/assets/rive-abc123.wasm");
    expect(String(h.setWasmUrl.mock.calls[0][0])).not.toMatch(/^https?:/);
    // and no public CDN as a second chance
    expect(h.setFallback).toHaveBeenCalledWith(null);
    expect(h.setThreads).toHaveBeenCalledWith(null);
  });

  it("shows the canvas, hidden from screen readers (the text is in the page)", () => {
    fakeRive();
    const { getByTestId } = mount();
    expect(getByTestId("rasheed-rive").getAttribute("aria-hidden")).toBe("true");
    expect(getByTestId("rive-canvas")).toBeTruthy();
  });

  it("writes state, emotion, the three flags, progress and the mouth into the state machine", async () => {
    const rive = fakeRive();
    mount();
    act(() => {
      controller.setState("explaining");
      controller.setEmotion("proud");
      controller.setThinking(true);
      controller.setProgress(40);
    });
    await waitFor(() => expect(value(rive, "state")).toBe(3)); // thinking outranks explaining
    expect(value(rive, "emotion")).toBe(5);
    expect(value(rive, "thinking")).toBe(true);
    expect(value(rive, "talking")).toBe(false);
    expect(value(rive, "progress")).toBe(40);
    act(() => {
      controller.setTalking(true);
      const w = new Float32Array(15);
      w[10] = 0.9;
      controller.setVisemes(w);
    });
    await waitFor(() => expect(value(rive, "state")).toBe(4)); // speaking
    expect(value(rive, "talking")).toBe(true);
    expect(value(rive, "viseme")).toBe(10);
  });

  it("sends the same physical gaze in an Arabic layout as in English (the artboard is never flipped)", async () => {
    const rive = fakeRive();
    const { unmount } = mount();
    act(() => controller.setGaze({ x: 0.6, y: 0.2 }));
    await waitFor(() => expect(value(rive, "lookX")).toBe(0.6));
    expect(value(rive, "lookY")).toBe(0.2);
    unmount();
    h.dir = "rtl";
    const arabic = fakeRive();
    mount();
    act(() => controller.setGaze({ x: 0.6, y: 0.2 }));
    await waitFor(() => expect(value(arabic, "lookX")).toBe(0.6));
    expect(value(arabic, "lookY")).toBe(0.2);
  });

  it("fires the trigger of a new one-shot state, once", async () => {
    const rive = fakeRive();
    mount();
    act(() => controller.setState("celebrating"));
    await waitFor(() => expect(rive.inputs.find((i) => i.name === "celebrate")!.fire).toHaveBeenCalledTimes(1));
    act(() => controller.setEmotion("happy")); // a face change is not a new one-shot
    expect(rive.inputs.find((i) => i.name === "celebrate")!.fire).toHaveBeenCalledTimes(1);
    act(() => controller.setState("greeting"));
    await waitFor(() => expect(rive.inputs.find((i) => i.name === "wave")!.fire).toHaveBeenCalledTimes(1));
  });

  it("refuses a file that breaks the contract and drives nothing", async () => {
    const rive = fakeRive({ drop: ["viseme", "celebrate"] });
    const onInvalid = vi.fn();
    mount(onInvalid);
    await waitFor(() => expect(onInvalid).toHaveBeenCalledTimes(1));
    expect(onInvalid.mock.calls[0][0]).toEqual(['missing number input "viseme"', 'missing trigger input "celebrate"']);
    act(() => controller.setState("thinking"));
    expect(value(rive, "state")).toBe(0);
  });

  it("refuses a file with the wrong artboard", async () => {
    fakeRive({ artboards: ["Something else"] });
    const onInvalid = vi.fn();
    mount(onInvalid);
    await waitFor(() => expect(onInvalid).toHaveBeenCalled());
    expect(onInvalid.mock.calls[0][0]).toContain('missing artboard "Rasheed"');
  });

  it("shows one still pose when the person asked for reduced motion", async () => {
    window.matchMedia = vi.fn().mockReturnValue({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }) as never;
    const rive = fakeRive();
    mount();
    await waitFor(() => expect(rive.pause).toHaveBeenCalled());
  });

  it("does not pause for a person who did not ask for reduced motion", async () => {
    const rive = fakeRive();
    mount();
    await waitFor(() => expect(rive.stateMachineInputs).toHaveBeenCalled());
    expect(rive.pause).not.toHaveBeenCalled();
  });
});
