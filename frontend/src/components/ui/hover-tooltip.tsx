import { lazy, Suspense, type ReactElement, type ReactNode } from "react";

const TooltipImpl = lazy(() =>
  import("@/components/ui/tooltip").then((m) => ({
    default: ({ label, children }: { label: ReactNode; children: ReactElement }) => (
      <m.Tooltip>
        <m.TooltipTrigger asChild>{children}</m.TooltipTrigger>
        <m.TooltipContent>{label}</m.TooltipContent>
      </m.Tooltip>
    ),
  })),
);

/**
 * A hover tooltip for controls that are on screen at first paint (the navbar). The control renders at once;
 * the tooltip code (radix + floating-ui) loads after, so it is not in the main chunk. Looks the same.
 */
export function HoverTooltip({ label, children }: { label: ReactNode; children: ReactElement }) {
  return (
    <Suspense fallback={children}>
      <TooltipImpl label={label}>{children}</TooltipImpl>
    </Suspense>
  );
}
