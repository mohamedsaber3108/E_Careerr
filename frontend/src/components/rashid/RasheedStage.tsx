import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { Rasheed3DOrFallback } from "./Rasheed3DOrFallback";
import { currentDirection } from "./rasheed-attention";
import { MODE_SPECS, effectiveMode, type RasheedMode } from "./rasheed-modes";
import { useRasheed } from "./rasheed-state";

interface Props {
  mode: RasheedMode;
  /** Voice is OFF today; a voice mode then shows as compact. */
  voiceAvailable?: boolean;
  className?: string;
}

/**
 * RasheedStage: one place on the page where Rasheed is shown in a presentation mode (spec 11 R16). Every stage reads
 * the page's single controller, so a full-size Rasheed and a floating one are always the same character doing the same
 * thing. A stage also tells the controller where it is, so gaze and pointing start from the right place.
 *
 * The caption is a polite live region, so a screen reader hears what Rasheed says. Tour controls are real buttons.
 */
export function RasheedStage({ mode, voiceAvailable = false, className = "" }: Props) {
  const { t } = useTranslation();
  const r = useRasheed();
  const ref = useRef<HTMLDivElement>(null);
  const shown = effectiveMode(mode, voiceAvailable);
  const spec = MODE_SPECS[shown];
  const active = !!r.message || !!r.attention.guide;
  const visible = !spec.onlyWhenActive || active;

  const { setAnchor } = r;
  useEffect(() => {
    if (!visible) return undefined;
    const report = () => {
      const el = ref.current;
      if (!el) return;
      const b = el.getBoundingClientRect();
      setAnchor({ left: b.left, top: b.top, width: b.width, height: b.height });
    };
    report();
    window.addEventListener("resize", report);
    return () => window.removeEventListener("resize", report);
  }, [visible, setAnchor]);

  if (!visible) return null;

  // Floating stages sit in the companion's corner (it is always on the right of the screen), above its avatar.
  const side = currentDirection() === "rtl" ? "start-4 md:start-6" : "end-4 md:end-6";
  const placement = spec.floating ? `fixed bottom-28 ${side} z-50` : "relative mx-auto";
  return (
    <div
      ref={ref}
      data-testid="rasheed-stage"
      data-mode={shown}
      data-variant={r.variant}
      className={`${placement} ${className}`}
      style={spec.width ? { width: spec.width } : { width: "100%", maxWidth: 440 }}
    >
      <Rasheed3DOrFallback frame={spec.frame} />
      {spec.caption && r.message ? (
        <p
          role="status"
          aria-live="polite"
          data-testid="rasheed-caption"
          className="mt-2 rounded-xl border bg-card px-3 py-2 text-sm text-card-foreground shadow-sm"
        >
          {r.message}
        </p>
      ) : null}
      {spec.tourControls && r.attention.guide ? (
        <div className="mt-2 flex items-center justify-between gap-2 text-xs" data-testid="rasheed-tour-controls">
          <button type="button" className="rounded-md border px-2 py-1" onClick={r.guidePrev}>
            {t("rashidStage.previous")}
          </button>
          <span aria-hidden="true">{r.attention.guide.index + 1} / {r.attention.guide.total}</span>
          <button type="button" className="rounded-md border px-2 py-1" onClick={r.guideNext}>
            {t("rashidStage.next")}
          </button>
          <button type="button" className="rounded-md border px-2 py-1" onClick={r.guideStop}>
            {t("rashidStage.stop")}
          </button>
        </div>
      ) : null}
    </div>
  );
}

export default RasheedStage;
