import { CheckCircle, AlertTriangle, ExternalLink } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";

interface DirectApplyBadgeProps {
  isVerified?: boolean;
  sourceUrl?: string;
  sourceName?: string;
  size?: "sm" | "md" | "lg";
  showTooltip?: boolean;
  isAr?: boolean;
  /** O19-8.3: the employer takes applications here on E-Career. */
  onPlatform?: boolean;
}

export const ON_PLATFORM_TEXT = {
  en: "Apply here on E-Career. Your application goes to the employer.",
  ar: "قدّم هنا عبر E-Career. يصل طلبك إلى صاحب العمل.",
};

export function DirectApplyBadge({
  isVerified = false,
  sourceUrl,
  sourceName,
  size = "md",
  showTooltip = true,
  isAr = false,
  onPlatform = false,
}: DirectApplyBadgeProps) {
  const sizeClasses = {
    sm: "text-xs px-2 py-0.5",
    md: "text-sm px-3 py-1",
    lg: "text-base px-4 py-1.5",
  };

  const iconSizes = {
    sm: "h-3 w-3",
    md: "h-4 w-4",
    lg: "h-5 w-5",
  };

  if (onPlatform) {
    const badge = (
      <Badge
        variant="default"
        className={`${sizeClasses[size]} gap-1.5 bg-success/15 text-success border-success/30 hover:bg-success/25`}
      >
        <CheckCircle className={iconSizes[size]} />
        <span className="font-medium">{isAr ? "التقديم عبر E-Career" : "Apply on E-Career"}</span>
      </Badge>
    );
    if (!showTooltip) return badge;
    return (
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>{badge}</TooltipTrigger>
          <TooltipContent className="max-w-xs">
            <p className="text-xs">{isAr ? ON_PLATFORM_TEXT.ar : ON_PLATFORM_TEXT.en}</p>
          </TooltipContent>
        </Tooltip>
      </TooltipProvider>
    );
  }

  if (isVerified) {
    const badge = (
      <Badge
        variant="default"
        className={`${sizeClasses[size]} gap-1.5 bg-success/15 text-success border-success/30 hover:bg-success/25`}
      >
        <CheckCircle className={iconSizes[size]} />
        <span className="font-medium">{isAr ? "تقديم مباشر" : "Direct Apply"}</span>
      </Badge>
    );

    if (!showTooltip) return badge;

    return (
      <TooltipProvider>
        <Tooltip>
          <TooltipTrigger asChild>{badge}</TooltipTrigger>
          <TooltipContent className="max-w-xs">
            <p className="font-medium mb-1">{isAr ? "✓ رابط تقديم مُتحقَّق منه" : "✓ Verified Direct Application"}</p>
            <p className="text-xs text-muted-foreground">
              {isAr
                ? `قدّم مباشرة في موقع ${sourceName || "الشركة"}. يصل طلبك إلى صاحب العمل مباشرة.`
                : `Apply directly at ${sourceName || "the company"}'s website. Your application goes straight to the employer.`}
            </p>
          </TooltipContent>
        </Tooltip>
      </TooltipProvider>
    );
  }

  // Not verified or aggregator source
  const badge = (
    <Badge
      variant="outline"
      className={`${sizeClasses[size]} gap-1.5 bg-warning/10 text-warning-foreground border-warning/30`}
    >
      <AlertTriangle className={iconSizes[size]} />
      <span className="font-medium">{isAr ? "لم يُتحقَّق بعد" : "Not verified yet"}</span>
    </Badge>
  );

  if (!showTooltip) return badge;

  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild>{badge}</TooltipTrigger>
        <TooltipContent className="max-w-xs">
          <p className="font-medium mb-1">{isAr ? "رابط التقديم غير مُتحقَّق منه" : "Apply link not verified"}</p>
          <p className="text-xs text-muted-foreground">
            {isAr
              ? "لم نتحقق من صفحة التقديم لدى صاحب العمل بعد، لذلك التقديم غير متاح حاليًا."
              : "We have not verified the employer's apply page yet, so applying is not available for now."}
          </p>
          {sourceUrl && (
            <p className="text-xs text-muted-foreground mt-2 flex items-center gap-1">
              <ExternalLink className="h-3 w-3 rtl:-scale-x-100" />
              <span className="truncate">{new URL(sourceUrl).hostname}</span>
            </p>
          )}
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  );
}

// Inline text version for smaller spaces
export function DirectApplyText({
  isVerified = false,
  className = "",
  isAr = false,
  onPlatform = false,
}: {
  isVerified?: boolean;
  className?: string;
  isAr?: boolean;
  onPlatform?: boolean;
}) {
  if (onPlatform) {
    return (
      <span className={`inline-flex items-center gap-1 text-sm text-success ${className}`}>
        <CheckCircle className="h-3.5 w-3.5" />
        <span>{isAr ? ON_PLATFORM_TEXT.ar : ON_PLATFORM_TEXT.en}</span>
      </span>
    );
  }
  if (isVerified) {
    return (
      <span className={`inline-flex items-center gap-1 text-sm text-success ${className}`}>
        <CheckCircle className="h-3.5 w-3.5" />
        <span>{isAr ? "قدّم مباشرة في موقع الشركة" : "Apply directly at company website"}</span>
      </span>
    );
  }

  return (
    <span className={`inline-flex items-center gap-1 text-sm text-warning-foreground ${className}`}>
      <ExternalLink className="h-3.5 w-3.5 rtl:-scale-x-100" />
      <span>{isAr ? "لم نتحقق من رابط التقديم بعد" : "Apply link not verified yet"}</span>
    </span>
  );
}
