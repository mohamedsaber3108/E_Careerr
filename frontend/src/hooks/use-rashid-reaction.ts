import { useCallback, useEffect, useRef, useState } from "react";
import { subscribeReactions, type RashidReaction } from "@/lib/rashidReactions";

const MIN_MS = 2000;
const MAX_MS = 60_000;

/**
 * The reaction Rashid is showing now, or null. It clears itself after the rule's ttl (2 to 60 seconds).
 * `reaction.message` is plain text: render it as a text node (an aria-live region for screen readers), never as HTML.
 */
export function useRashidReaction(): { reaction: RashidReaction | null; dismiss: () => void } {
  const [reaction, setReaction] = useState<RashidReaction | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const dismiss = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    setReaction(null);
  }, []);

  useEffect(() => {
    const off = subscribeReactions((next) => {
      if (timer.current) clearTimeout(timer.current);
      timer.current = null;
      setReaction(next);
      if (!next) return;
      timer.current = setTimeout(
        () => {
          timer.current = null;
          setReaction(null);
        },
        Math.min(MAX_MS, Math.max(MIN_MS, next.ttl * 1000)),
      );
    });
    return () => {
      off();
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);

  return { reaction, dismiss };
}
