import { lazy, Suspense, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export interface LazySelectOption {
  value: string;
  label: string;
}

export interface LazySelectProps {
  value: string;
  onValueChange: (value: string) => void;
  options: LazySelectOption[];
  triggerClassName?: string;
  ariaLabel?: string;
  ariaLabelledby?: string;
  /** Optional icon shown before the value inside the trigger. */
  icon?: ReactNode;
}

const Impl = lazy(() => import("./lazy-select-impl"));

/** Same classes as SelectTrigger in ./select.tsx, so the placeholder looks identical. */
const TRIGGER =
  "flex h-10 w-full items-center justify-between rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 [&>span]:line-clamp-1";

/**
 * A Select whose dropdown code loads after first paint. Until then it shows the same trigger with the current
 * value (a skeleton of the control), so the page looks the same and nothing jumps.
 */
export function LazySelect(props: LazySelectProps) {
  const current = props.options.find((o) => o.value === props.value)?.label ?? "";
  const placeholder = (
    <button
      type="button"
      role="combobox"
      aria-expanded={false}
      aria-label={props.ariaLabel}
      aria-labelledby={props.ariaLabelledby}
      aria-busy="true"
      className={cn(TRIGGER, props.triggerClassName)}
      data-testid="lazy-select-placeholder"
    >
      {props.icon}
      <span>{current}</span>
      <ChevronDown className="h-4 w-4 opacity-50" aria-hidden="true" />
    </button>
  );
  return (
    <Suspense fallback={placeholder}>
      <Impl {...props} />
    </Suspense>
  );
}
