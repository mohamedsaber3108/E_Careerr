import { Suspense, type ReactNode } from "react";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Below-the-fold landing sections load after first paint. While a section's code loads, this keeps its
 * space (no layout jump) and shows a quiet skeleton in the theme's muted colour (works in dark and light).
 */
export function SectionSkeleton({ minHeight = 320 }: { minHeight?: number }) {
  return (
    <div className="section-y" aria-hidden="true" data-testid="section-skeleton">
      <div className="container space-y-4" style={{ minHeight }}>
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-10 w-2/3 max-w-xl" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Skeleton className="h-32" />
          <Skeleton className="h-32" />
          <Skeleton className="h-32" />
        </div>
      </div>
    </div>
  );
}

export function LazySection({ children, minHeight }: { children: ReactNode; minHeight?: number }) {
  return <Suspense fallback={<SectionSkeleton minHeight={minHeight} />}>{children}</Suspense>;
}
