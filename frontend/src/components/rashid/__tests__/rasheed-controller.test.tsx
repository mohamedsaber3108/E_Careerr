/** Spec 11 R14: the extended controller. The first version's calls behave as before; the new ones follow priority. */
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RasheedProvider, useRasheed, type RasheedExpressionName } from "../rasheed-state";

const wrapper = ({ children }: { children: ReactNode }) => <RasheedProvider>{children}</RasheedProvider>;
const setup = () => renderHook(() => useRasheed(), { wrapper });

describe("first version, unchanged", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("starts idle and neutral", () => {
    const { result } = setup();
    expect(result.current.state).toBe("idle");
    expect(result.current.semantic).toBe("idle");
    expect(result.current.expression).toBe("neutral");
    expect(result.current.progress).toBe(0);
  });

  it("setState with an old name still reports the old name, and the semantic name too", () => {
    const { result } = setup();
    act(() => result.current.setState("talking"));
    expect(result.current.state).toBe("talking");
    expect(result.current.semantic).toBe("speaking");
    act(() => result.current.setState("holdingScreen"));
    expect(result.current.state).toBe("holdingScreen");
    expect(result.current.semantic).toBe("demonstrating");
    act(() => result.current.setState("listening"));
    expect(result.current.state).toBe("listening");
    expect(result.current.isTalking).toBe(false); // setState replaces, as before
  });

  it("a one-shot returns to idle by itself", () => {
    const { result } = setup();
    act(() => result.current.setState("celebrating"));
    expect(result.current.state).toBe("celebrating");
    act(() => vi.advanceTimersByTime(2500));
    expect(result.current.state).toBe("idle");
  });

  it("say and hush", () => {
    const { result } = setup();
    act(() => result.current.say("Hello"));
    expect(result.current.state).toBe("talking");
    expect(result.current.message).toBe("Hello");
    expect(result.current.expression).toBe("encouraging");
    act(() => result.current.hush());
    expect(result.current.state).toBe("idle");
    expect(result.current.message).toBeNull();
  });

  it("react still replaces what was playing (first version)", () => {
    const { result } = setup();
    act(() => result.current.say("Hello"));
    act(() => result.current.react("celebrating"));
    expect(result.current.state).toBe("celebrating");
  });
});

describe("the 17 states through setState", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("every semantic name can be set and reads back, with an old name for old renderers", () => {
    const { result } = setup();
    const expectLegacy: Record<string, string> = {
      idle: "idle", greeting: "greeting", listening: "listening", thinking: "thinking", speaking: "talking",
      explaining: "talking", pointing: "pointing", demonstrating: "holdingScreen", encouraging: "reacting",
      celebrating: "celebrating", warning: "reacting", confused: "reacting", empathetic: "reacting", error: "reacting",
      success: "celebrating", sleeping: "idle", hidden: "idle",
    };
    for (const [semantic, legacy] of Object.entries(expectLegacy)) {
      act(() => result.current.setState(semantic as never));
      expect(result.current.semantic).toBe(semantic);
      expect(result.current.state).toBe(legacy);
    }
  });

  it("an unknown name is ignored", () => {
    const { result } = setup();
    act(() => result.current.setState("explaining"));
    act(() => result.current.setState("dancing" as never));
    expect(result.current.semantic).toBe("explaining");
  });

  it("persistent states stay, one-shot states leave after their time", () => {
    const { result } = setup();
    act(() => result.current.setState("explaining"));
    act(() => vi.advanceTimersByTime(10_000));
    expect(result.current.semantic).toBe("explaining");
    act(() => result.current.setState("warning"));
    expect(result.current.semantic).toBe("warning");
    act(() => vi.advanceTimersByTime(2500));
    expect(result.current.semantic).toBe("idle");
  });

  it("an error stays until it is cleared", () => {
    const { result } = setup();
    act(() => result.current.setState("error"));
    act(() => vi.advanceTimersByTime(20_000));
    expect(result.current.semantic).toBe("error");
    act(() => result.current.setState("idle"));
    expect(result.current.semantic).toBe("idle");
  });
});

describe("layers and priority", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("the face layer changes while the body speaks", () => {
    const { result } = setup();
    act(() => result.current.setTalking(true));
    act(() => result.current.setEmotion("proud"));
    expect(result.current.semantic).toBe("speaking");
    expect(result.current.expression).toBe("proud");
  });

  it("setEmotion ignores an unknown name", () => {
    const { result } = setup();
    act(() => result.current.setEmotion("angry" as RasheedExpressionName));
    expect(result.current.expression).toBe("neutral");
  });

  it("the three flags combine and the highest priority shows", () => {
    const { result } = setup();
    act(() => result.current.setThinking(true));
    expect(result.current.semantic).toBe("thinking");
    act(() => result.current.setListening(true));
    expect(result.current.semantic).toBe("listening");
    act(() => result.current.setTalking(true));
    expect(result.current.semantic).toBe("speaking");
    expect([result.current.isThinking, result.current.isListening, result.current.isTalking]).toEqual([true, true, true]);
    act(() => result.current.setTalking(false));
    expect(result.current.semantic).toBe("listening");
    act(() => result.current.setListening(false));
    act(() => result.current.setThinking(false));
    expect(result.current.semantic).toBe("idle");
  });

  it("turning the mouth off clears the visemes", () => {
    const { result } = setup();
    act(() => result.current.setTalking(true));
    act(() => result.current.setVisemes(new Float32Array(15)));
    expect(result.current.visemes).not.toBeNull();
    act(() => result.current.setTalking(false));
    expect(result.current.visemes).toBeNull();
  });

  it("playReaction is dropped while speaking, listening or thinking, but still moves the face", () => {
    const { result } = setup();
    act(() => result.current.setTalking(true));
    const epoch = result.current.epoch;
    act(() => result.current.playReaction("celebrating", "proud"));
    expect(result.current.semantic).toBe("speaking");
    expect(result.current.expression).toBe("proud");
    expect(result.current.epoch).toBe(epoch); // nothing new for a renderer to replay
    act(() => result.current.setTalking(false));
    expect(result.current.semantic).toBe("idle"); // and it was not queued
  });

  it("playReaction plays over idle and returns to idle", () => {
    const { result } = setup();
    act(() => result.current.playReaction("success", "proud"));
    expect(result.current.semantic).toBe("success");
    expect(result.current.state).toBe("celebrating");
    act(() => vi.advanceTimersByTime(2500));
    expect(result.current.semantic).toBe("idle");
  });

  it("a reaction ending does not stop a person who started speaking meanwhile", () => {
    const { result } = setup();
    act(() => result.current.playReaction("warning"));
    act(() => result.current.setTalking(true));
    act(() => vi.advanceTimersByTime(2500));
    expect(result.current.semantic).toBe("speaking");
  });

  it("an error outranks speaking and a reaction cannot cover it", () => {
    const { result } = setup();
    act(() => result.current.setTalking(true));
    act(() => result.current.setState("error"));
    expect(result.current.semantic).toBe("error");
    act(() => result.current.playReaction("celebrating"));
    expect(result.current.semantic).toBe("error");
  });

  it("hidden wins over everything until idle", () => {
    const { result } = setup();
    act(() => result.current.setState("hidden"));
    act(() => result.current.setTalking(true));
    expect(result.current.semantic).toBe("hidden");
    act(() => result.current.setState("idle"));
    expect(result.current.semantic).toBe("idle");
  });

  it("progress is clamped to 0..100", () => {
    const { result } = setup();
    act(() => result.current.setProgress(140));
    expect(result.current.progress).toBe(100);
    act(() => result.current.setProgress(-5));
    expect(result.current.progress).toBe(0);
    act(() => result.current.setProgress(42));
    expect(result.current.progress).toBe(42);
    act(() => result.current.setProgress(Number.NaN));
    expect(result.current.progress).toBe(0);
  });

  it("reset clears every flag, the message, the progress, the gaze and the face", () => {
    const { result } = setup();
    act(() => {
      result.current.say("Hi", "proud");
      result.current.setThinking(true);
      result.current.setProgress(60);
      result.current.setGaze({ x: 1, y: -1 });
    });
    act(() => result.current.reset());
    expect(result.current.semantic).toBe("idle");
    expect([result.current.isTalking, result.current.isListening, result.current.isThinking]).toEqual([false, false, false]);
    expect(result.current.message).toBeNull();
    expect(result.current.progress).toBe(0);
    expect(result.current.gaze).toEqual({ x: 0, y: 0 });
    expect(result.current.expression).toBe("neutral");
  });
});

describe("no provider", () => {
  it("every new call is a safe no-op", () => {
    const { result } = renderHook(() => useRasheed());
    expect(() => {
      result.current.setTalking(true);
      result.current.setListening(true);
      result.current.setThinking(true);
      result.current.setProgress(10);
      result.current.setEmotion("proud");
      result.current.playReaction("celebrating");
      result.current.reset();
    }).not.toThrow();
    expect(result.current.semantic).toBe("idle");
  });
});
