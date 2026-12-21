import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { LazySelectProps } from "./lazy-select";

/** The real radix Select behind LazySelect. Its code (radix select, popper, floating-ui) loads after first paint. */
export default function LazySelectImpl({
  value, onValueChange, options, triggerClassName, ariaLabel, ariaLabelledby, icon,
}: LazySelectProps) {
  return (
    <Select value={value} onValueChange={onValueChange}>
      <SelectTrigger className={triggerClassName} aria-label={ariaLabel} aria-labelledby={ariaLabelledby}>
        {icon}
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {/* radix throws on an empty value and the whole page falls into the error screen,
            so an option without a value (e.g. a job source saved without a slug) is left out */}
        {options.filter((o) => o.value !== "").map((o) => (
          <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
