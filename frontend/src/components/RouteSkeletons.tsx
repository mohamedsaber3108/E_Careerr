/**
 * Placeholders for the lazy route chunks. The job routes get a skeleton laid out like the page (same container,
 * same two-column grid, similar block heights) so the page does not jump when the chunk arrives. Every other route
 * keeps the small spinner. The "Loading" text comes from i18n/route-loading.ts in the page language.
 */
import { useLocation } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { useTheme } from "@/hooks/use-theme";
import { routeLoading } from "@/i18n/route-loading";

export type RouteSkeletonKind = "list" | "detail" | "spinner";

/** Which placeholder fits a path. Public and in-app job and company routes share the same page shapes. */
export function skeletonKindFor(pathname: string): RouteSkeletonKind {
  if (/^\/(app\/)?jobs\/?$/.test(pathname)) return "list";
  if (/^\/(app\/)?(jobs|companies)\/[^/]+\/?$/.test(pathname)) return "detail";
  return "spinner";
}

function ListSkeleton() {
  return (
    <div className="container py-8 max-w-5xl space-y-4" aria-hidden="true" data-testid="route-skeleton-list">
      <Skeleton className="h-9 w-56" />
      <Skeleton className="h-11 w-full rounded-xl" />
      <div className="flex gap-2">
        <Skeleton className="h-9 w-28 rounded-xl" />
        <Skeleton className="h-9 w-28 rounded-xl" />
        <Skeleton className="h-9 w-28 rounded-xl" />
      </div>
      {Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-32 w-full rounded-xl" />)}
    </div>
  );
}

function DetailSkeleton() {
  return (
    <div className="container py-8 max-w-5xl" aria-hidden="true" data-testid="route-skeleton-detail">
      <Skeleton className="mb-6 h-4 w-64" />
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Skeleton className="h-10 w-3/4" />
          <Skeleton className="h-5 w-1/3" />
          <Skeleton className="h-28 w-full rounded-xl" />
          <Skeleton className="h-64 w-full rounded-xl" />
        </div>
        <div className="space-y-4">
          <Skeleton className="h-72 w-full rounded-xl" />
          <Skeleton className="h-40 w-full rounded-xl" />
        </div>
      </div>
    </div>
  );
}

export function RouteSkeleton() {
  const { pathname } = useLocation();
  const { lang } = useTheme();
  const text = lang === "ar" ? routeLoading.ar : routeLoading.en;
  const kind = skeletonKindFor(pathname);
  return (
    <div role="status" aria-live="polite" aria-busy="true">
      <span className="sr-only">{text}</span>
      {kind === "list" && <ListSkeleton />}
      {kind === "detail" && <DetailSkeleton />}
      {kind === "spinner" && (
        <div className="flex items-center justify-center py-32">
          <Loader2 className="h-8 w-8 animate-spin text-primary" aria-hidden="true" />
        </div>
      )}
    </div>
  );
}
