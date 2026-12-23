import type { AttentionRect } from "./rasheed-attention";
import { RASHEED_PALETTE } from "./rasheed-tokens";

/**
 * The ring Rasheed draws around a real element (spec 11 R15). It sits above the page, never takes a click or focus,
 * and is hidden from screen readers: the same information reaches them through the caption Rasheed shows. The pulse
 * stops when the person asked for reduced motion (the `motion-safe` prefix).
 */
export function RasheedHighlight({ rect }: { rect: AttentionRect | null }) {
  if (!rect) return null;
  const pad = 6;
  return (
    <div
      aria-hidden="true"
      data-testid="rasheed-highlight"
      className="pointer-events-none fixed z-[60] rounded-xl border-2 motion-safe:animate-pulse"
      style={{
        left: rect.left - pad,
        top: rect.top - pad,
        width: rect.width + pad * 2,
        height: rect.height + pad * 2,
        borderColor: RASHEED_PALETTE.accent,
      }}
    />
  );
}
