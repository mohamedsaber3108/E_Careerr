/**
 * Rashid reactions (spec 11 task 5). A reaction reaches the browser two ways: in the response of an event post
 * (polling path, see lib/track.ts) and pushed on the open Rashid socket. Both call publishReaction(); the id makes
 * sure one reaction is shown once. The text is plain text: render it as a text node, never as HTML.
 */
export interface RashidReaction {
  id: number;
  state: string;
  expression: string;
  message_key: string;
  message: string;
  params: Record<string, unknown>;
  ttl: number;
  celebration: boolean;
  theme: string;
}

/** A reaction to show, or null: the screen must forget the current one (sign-out). */
type Listener = (reaction: RashidReaction | null) => void;

const listeners = new Set<Listener>();
const seen: number[] = [];
const REMEMBER = 20;

/** The reaction when `raw` has the expected shape, else null (a bad payload must never break the page). */
export function parseReaction(raw: unknown): RashidReaction | null {
  if (!raw || typeof raw !== "object") return null;
  const r = raw as Record<string, unknown>;
  if (typeof r.id !== "number" || typeof r.message !== "string" || !r.message.trim()) return null;
  if (typeof r.state !== "string") return null;
  return {
    id: r.id,
    state: r.state,
    expression: typeof r.expression === "string" ? r.expression : "",
    message_key: typeof r.message_key === "string" ? r.message_key : "",
    message: r.message,
    params: r.params && typeof r.params === "object" ? (r.params as Record<string, unknown>) : {},
    ttl: typeof r.ttl === "number" && r.ttl > 0 ? r.ttl : 8,
    celebration: r.celebration === true,
    theme: typeof r.theme === "string" ? r.theme : "",
  };
}

function notify(reaction: RashidReaction | null): void {
  listeners.forEach((fn) => {
    try {
      fn(reaction);
    } catch {
      // one broken listener must not stop the others
    }
  });
}

export function publishReaction(raw: unknown): boolean {
  const reaction = parseReaction(raw);
  if (!reaction || seen.includes(reaction.id)) return false;
  seen.push(reaction.id);
  if (seen.length > REMEMBER) seen.shift();
  notify(reaction);
  return true;
}

let epoch = 0;

/** Changes at every sign-out. A request that started before it must not publish its answer after it. */
export function reactionEpoch(): number {
  return epoch;
}

/** Sign-out: the next person on this screen must not see the last person's reaction. */
export function clearReactions(): void {
  epoch += 1;
  seen.length = 0;
  notify(null);
}

export function subscribeReactions(fn: Listener): () => void {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}

/** Test helper: forget what was shown. */
export function _resetReactionsForTests(): void {
  seen.length = 0;
  listeners.clear();
}
