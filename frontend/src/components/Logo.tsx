import { cn } from "@/lib/utils";
import { UsamLogo } from "@/components/brand/UsamLogo";

/**
 * Compatibility layer: Logo, LogoMark and LogoLockup keep their old props so
 * no caller changes, and all of them now render the official USAM PNG
 * through UsamLogo. `animated` and `markOnly` are accepted and ignored: the
 * official logo has no separate mark and no letter animation.
 */

interface LogoProps {
  /** Height utility class, e.g. "h-7". Width follows the image ratio. */
  className?: string;
  variant?: "auto" | "onDark";
  markOnly?: boolean;
  animated?: boolean;
  alt?: string;
}

export function Logo({ className, variant = "auto" }: LogoProps) {
  return <UsamLogo onDark={variant === "onDark"} className={className} />;
}

/** Was a square monogram chip. The official logo has no mark, so it is the logo at chip height. */
export function LogoMark({
  className,
  variant = "auto",
}: {
  className?: string;
  variant?: "auto" | "onDark";
  animated?: boolean;
}) {
  return <UsamLogo onDark={variant === "onDark"} className={cn("h-8", className)} />;
}

export function LogoLockup({
  className,
  variant = "auto",
}: {
  className?: string;
  variant?: "auto" | "onDark";
  withMark?: boolean;
}) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <UsamLogo onDark={variant === "onDark"} className="h-[28px]" />
    </span>
  );
}
