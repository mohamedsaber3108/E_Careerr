import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useRashidReaction } from "@/hooks/use-rashid-reaction";
import { _resetReactionsForTests, publishReaction } from "@/lib/rashidReactions";
import { clearTokens } from "@/services/client";

const reaction = { id: 21, state: "celebrating", message: "Your CV is in.", ttl: 8 };

describe("sign-out clears Rashid's bubble", () => {
  beforeEach(() => {
    _resetReactionsForTests();
    const data = new Map<string, string>(); // the shared setup mocks localStorage with no-ops
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, String(v)),
      removeItem: (k: string) => void data.delete(k),
      clear: () => data.clear(),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("clearTokens() empties the hook and lets the same id show again", () => {
    const { result } = renderHook(() => useRashidReaction());
    act(() => void publishReaction(reaction));
    expect(result.current.reaction?.id).toBe(21);
    act(() => clearTokens());
    expect(result.current.reaction).toBeNull();
    act(() => void publishReaction(reaction));
    expect(result.current.reaction?.id).toBe(21);
  });
});
