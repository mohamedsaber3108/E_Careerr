/**
 * FE-09: the success animation. A ring and a tick draw themselves once, then stay still.
 * Off under prefers-reduced-motion (see styles/state-motion.css). Decorative: the message next to it says what happened.
 */
import { cn } from "@/lib/utils";

export function SuccessCheck({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 52 52"
      aria-hidden="true"
      focusable="false"
      data-testid="success-check"
      className={cn("state-success h-12 w-12 text-success", className)}
      fill="none"
      stroke="currentColor"
      strokeWidth={3}
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <circle className="state-success-ring" cx="26" cy="26" r="23" pathLength={100} />
      <path className="state-success-tick" d="M15 27 l7 7 l15 -16" pathLength={100} />
    </svg>
  );
}
