import { act, render, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { EXPRESSION_FACE, vectorFace } from "../expression-map";
import { RasheedAvatar } from "../RasheedAvatar";
import {
  EMOTION_BODY,
  RASHEED_EXPRESSIONS,
  RasheedProvider,
  isRasheedExpression,
  useRasheed,
  type RasheedExpressionName,
} from "../rasheed-state";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (k: string) => k }) }));

const wrapper = ({ children }: { children: ReactNode }) => <RasheedProvider>{children}</RasheedProvider>;
const NEW: RasheedExpressionName[] = [
  "curious", "proud", "concerned", "celebrating", "sleepy", "alert", "empathetic", "thinking",
];

describe("spec 11 R1: emotion vocabulary", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("keeps the original four and adds the eight new names", () => {
    expect(RASHEED_EXPRESSIONS.slice(0, 4)).toEqual(["neutral", "happy", "encouraging", "focused"]);
    for (const name of NEW) expect(RASHEED_EXPRESSIONS).toContain(name);
    expect(new Set(RASHEED_EXPRESSIONS).size).toBe(12);
    expect(isRasheedExpression("proud")).toBe(true);
    expect(isRasheedExpression("angry")).toBe(false);
    expect(isRasheedExpression(3)).toBe(false);
  });

  it("every expression has a body reaction and a vector face", () => {
    for (const name of RASHEED_EXPRESSIONS) {
      expect(EMOTION_BODY[name]).toBeTruthy();
      expect(["idle", "greeting", "thinking", "talking"]).toContain(EXPRESSION_FACE[name]);
    }
  });

  it("react() without an expression behaves as before", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.react("celebrating"));
    expect(result.current.state).toBe("celebrating");
    expect(result.current.expression).toBe("neutral");
    act(() => vi.advanceTimersByTime(2500));
    expect(result.current.state).toBe("idle");
  });

  it("react() with an expression sets it, and emote() plays the emotion's body reaction", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    act(() => result.current.react("reacting", "concerned"));
    expect(result.current.expression).toBe("concerned");
    act(() => result.current.emote("proud"));
    expect(result.current.expression).toBe("proud");
    expect(result.current.state).toBe("celebrating");
    act(() => result.current.emote("alert"));
    expect(result.current.state).toBe("pointing");
  });

  it("emote() ignores an unknown name", () => {
    const { result } = renderHook(() => useRasheed(), { wrapper });
    const before = result.current.epoch;
    act(() => result.current.emote("angry" as RasheedExpressionName));
    expect(result.current.expression).toBe("neutral");
    expect(result.current.epoch).toBe(before);
  });

  it("works with no provider (no-op controller)", () => {
    const { result } = renderHook(() => useRasheed());
    expect(() => result.current.emote("curious")).not.toThrow();
  });
});

describe("vector renderer maps every expression", () => {
  it("talking and thinking states win; old face names still work", () => {
    expect(vectorFace("happy", "talking")).toBe("talking");
    expect(vectorFace("happy", "thinking")).toBe("thinking");
    expect(vectorFace("curious")).toBe("thinking");
    expect(vectorFace("celebrating")).toBe("greeting");
    expect(vectorFace("sleepy")).toBe("idle");
    expect(vectorFace("greeting")).toBe("greeting");
    expect(vectorFace("talking")).toBe("talking");
    expect(vectorFace(undefined, "celebrating")).toBe("greeting");
    expect(vectorFace("nonsense")).toBe("idle");
  });

  it("the avatar renders every new expression without crashing", () => {
    for (const name of NEW) {
      const { container, unmount } = render(<RasheedAvatar expression={name} size={40} ring={false} />);
      expect(container.querySelector("svg")).not.toBeNull();
      unmount();
    }
  });
});
