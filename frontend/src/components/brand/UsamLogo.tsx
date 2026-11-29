import { cn } from "@/lib/utils";

/** Official USAM logo (PNG, owner brand). No SVG, no tracing. */
const SOURCES = {
  full: { src: "/brand/usam-logo.png", width: 900, height: 491 },
  navigation: { src: "/brand/usam-navigation-logo.png", width: 1000, height: 559 },
} as const;

interface UsamLogoProps {
  variant?: keyof typeof SOURCES;
  /** Always show the light version (for dark backgrounds). */
  onDark?: boolean;
  className?: string;
}

/**
 * The PNG is dark ink. Light theme: multiply removes a white box.
 * Dark/night theme (and onDark): invert + screen gives light ink.
 */
export function UsamLogo({ variant = "navigation", onDark = false, className }: UsamLogoProps) {
  const { src, width, height } = SOURCES[variant];
  return (
    <img
      src={src}
      width={width}
      height={height}
      alt="USAM"
      decoding="async"
      className={cn(
        "h-7 w-auto select-none",
        onDark
          ? "invert mix-blend-screen"
          : "mix-blend-multiply dark:invert dark:mix-blend-screen night:invert night:mix-blend-screen",
        className,
      )}
    />
  );
}
