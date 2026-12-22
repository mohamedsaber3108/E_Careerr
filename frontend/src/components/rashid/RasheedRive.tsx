import { useEffect, useRef } from "react";
import { RuntimeLoader, useRive } from "@rive-app/react-canvas";
// Self-hosted: Vite emits the WASM into our own build, so the runtime never asks a public CDN for it (decision 0012).
import riveWasmUrl from "@rive-app/canvas/rive.wasm?url";
import { useTheme } from "@/hooks/use-theme";
import { useRasheed } from "./rasheed-state";
import {
  RIVE_ARTBOARD,
  RIVE_ASSET_URL,
  RIVE_INPUT_TYPE,
  RIVE_STATE_MACHINE,
  TRIGGER_FOR_STATE,
  checkRiveContract,
  emotionIndex,
  mirrorGaze,
  stateIndex,
  strongestViseme,
  type RiveFileInfo,
  type RiveInputKind,
} from "./rasheed-rive-contract";

RuntimeLoader.setWasmUrl(riveWasmUrl);
// No public CDN as a second chance either: the runtime's own defaults are jsDelivr (fallback WASM) and unpkg (threads).
// If our file fails to load, the character falls back to the vector renderer, not to a third party.
RuntimeLoader.setWasmFallbackUrl(null);
RuntimeLoader.setWasmThreadsUrl(null);

interface RiveInput {
  name: string;
  type: number;
  value?: number | boolean;
  fire?: () => void;
}

interface Props {
  className?: string;
  /** Called once with the reasons when the delivered file breaks the contract; the parent then shows the vector. */
  onInvalid?: (problems: string[]) => void;
}

/**
 * The Rive renderer (spec 11 task 8). It reads the one shared controller and writes the artist contract's inputs:
 * `state`, `emotion`, the three flags, the gaze (mirrored in Arabic), `progress`, `viseme`, and the triggers for the
 * one-shot states. It never decides anything itself, so the Rive character and the vector character behave the same.
 *
 * Loaded lazily, after first paint, and only when the renderer switch is on and the asset probe passed. A file that
 * fails the contract is refused (`onInvalid`). With `prefers-reduced-motion` it shows one still pose.
 */
export function RasheedRive({ className = "", onInvalid }: Props) {
  const rasheed = useRasheed();
  const { dir } = useTheme();
  const inputs = useRef<Record<string, RiveInput>>({});
  const loaded = useRef(false);
  const lastEpoch = useRef(rasheed.epoch);

  const { rive, RiveComponent } = useRive({
    src: RIVE_ASSET_URL,
    artboard: RIVE_ARTBOARD,
    stateMachines: RIVE_STATE_MACHINE,
    autoplay: true,
    onLoad: () => undefined,
    onLoadError: () => onInvalid?.(["the file could not be loaded"]),
  });

  // Once the file is open: check it against the contract, then keep its inputs.
  useEffect(() => {
    if (!rive || loaded.current) return;
    loaded.current = true;
    const list = (rive.stateMachineInputs(RIVE_STATE_MACHINE) ?? []) as unknown as RiveInput[];
    const info: RiveFileInfo = {
      artboards: (rive.contents?.artboards ?? []).map((a: { name: string }) => a.name),
      stateMachines: (rive.contents?.artboards ?? []).flatMap((a: { stateMachines?: { name: string }[] }) =>
        (a.stateMachines ?? []).map((s) => s.name)),
      inputs: list.map((i) => ({ name: i.name, kind: (RIVE_INPUT_TYPE[i.type] ?? "number") as RiveInputKind })),
    };
    const report = checkRiveContract(info);
    if (!report.ok) {
      onInvalid?.(report.problems);
      return;
    }
    inputs.current = Object.fromEntries(list.map((i) => [i.name, i]));
    if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) rive.pause();
  }, [rive, onInvalid]);

  const set = (name: string, value: number | boolean) => {
    const input = inputs.current[name];
    if (input && input.value !== value) input.value = value;
  };

  // Face, body and mouth layers: copy the controller into the state machine.
  useEffect(() => {
    if (!Object.keys(inputs.current).length) return;
    const rtl = dir === "rtl";
    set("state", stateIndex(rasheed.semantic));
    set("emotion", emotionIndex(rasheed.expression));
    set("talking", rasheed.isTalking);
    set("listening", rasheed.isListening);
    set("thinking", rasheed.isThinking);
    set("lookX", mirrorGaze(rasheed.gaze.x, rtl));
    set("lookY", Math.max(-1, Math.min(1, rasheed.gaze.y)));
    set("progress", rasheed.progress);
    set("viseme", strongestViseme(rasheed.visemes));
    if (rasheed.epoch !== lastEpoch.current) {
      lastEpoch.current = rasheed.epoch;
      const trigger = TRIGGER_FOR_STATE[rasheed.semantic];
      if (trigger) inputs.current[trigger]?.fire?.();
    }
  });

  return (
    <div className={`relative h-full w-full ${className}`} data-testid="rasheed-rive" aria-hidden="true">
      <RiveComponent />
    </div>
  );
}

export default RasheedRive;
