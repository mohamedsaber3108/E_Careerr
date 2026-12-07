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
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
