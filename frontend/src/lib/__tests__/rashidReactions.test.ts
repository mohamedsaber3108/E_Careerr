import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useRashidReaction } from "@/hooks/use-rashid-reaction";
import { _resetReactionsForTests, clearReactions, parseReaction, publishReaction, subscribeReactions } from "../rashidReactions";

const good = {
  id: 5,
  state: "celebrating",
  expression: "proud",
  message_key: "cv-uploaded",
  message: "Your CV is in.",
  params: {},
  ttl: 8,
  celebration: true,
  theme: "",
};

beforeEach(() => _resetReactionsForTests());
afterEach(() => vi.useRealTimers());

describe("parseReaction", () => {
  it("accepts a full reaction and fills defaults", () => {
    expect(parseReaction(good)).toEqual(good);
    expect(parseReaction({ id: 1, state: "idle", message: "Hi" })).toMatchObject({ ttl: 8, celebration: false });
  });

  it("refuses payloads without an id, a state or a text", () => {
    for (const bad of [null, "x", 3, {}, { ...good, id: "5" }, { ...good, message: "  " }, { ...good, state: 1 }]) {
      expect(parseReaction(bad)).toBeNull();
    }
  });

  it("keeps markup as plain text, it is never parsed", () => {
    expect(parseReaction({ ...good, message: "<b>hi</b>" })?.message).toBe("<b>hi</b>");
  });
});

describe("publishReaction", () => {
  it("tells every listener once and ignores the same id from the second channel", () => {
    const seen = vi.fn();
    subscribeReactions(seen);
    expect(publishReaction(good)).toBe(true);
    expect(publishReaction({ ...good })).toBe(false); // the socket copy of the same reaction
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("a broken listener does not stop the others, and unsubscribe works", () => {
    const ok = vi.fn();
    subscribeReactions(() => {
      throw new Error("boom");
    });
    const off = subscribeReactions(ok);
    publishReaction(good);
    expect(ok).toHaveBeenCalledTimes(1);
    off();
    publishReaction({ ...good, id: 6 });
    expect(ok).toHaveBeenCalledTimes(1);
  });

  it("returns false for a bad payload", () => {
    expect(publishReaction({ nope: true })).toBe(false);
  });
});

describe("useRashidReaction", () => {
  it("shows the reaction, then clears it after the ttl", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useRashidReaction());
    expect(result.current.reaction).toBeNull();
    act(() => void publishReaction(good));
    expect(result.current.reaction?.message).toBe("Your CV is in.");
    act(() => void vi.advanceTimersByTime(7_900));
    expect(result.current.reaction).not.toBeNull();
    act(() => void vi.advanceTimersByTime(200));
    expect(result.current.reaction).toBeNull();
  });

  it("forgets the current reaction on sign-out and shows the same id again for the next person", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useRashidReaction());
    act(() => void publishReaction(good));
    expect(result.current.reaction).not.toBeNull();
    act(() => clearReactions());
    expect(result.current.reaction).toBeNull();
    act(() => void vi.advanceTimersByTime(60_000)); // the old timer is gone: nothing fires later
    act(() => void publishReaction(good));
    expect(result.current.reaction?.id).toBe(5);
  });

  it("clamps a huge ttl to one minute and can be dismissed", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useRashidReaction());
    act(() => void publishReaction({ ...good, id: 9, ttl: 9999 }));
    act(() => void vi.advanceTimersByTime(59_000));
    expect(result.current.reaction).not.toBeNull();
    act(() => void vi.advanceTimersByTime(1_100)); // past 60 s: the upper clamp ended it
    expect(result.current.reaction).toBeNull();
    act(() => void publishReaction({ ...good, id: 10 }));
    act(() => result.current.dismiss());
    expect(result.current.reaction).toBeNull();
  });

  it("keeps a very short ttl on screen for at least two seconds", () => {
    vi.useFakeTimers();
    const { result } = renderHook(() => useRashidReaction());
    act(() => void publishReaction({ ...good, id: 11, ttl: 0.1 }));
    act(() => void vi.advanceTimersByTime(1_900));
    expect(result.current.reaction).not.toBeNull();
    act(() => void vi.advanceTimersByTime(200));
    expect(result.current.reaction).toBeNull();
  });
});
