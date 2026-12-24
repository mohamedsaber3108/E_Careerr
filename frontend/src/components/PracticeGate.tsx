import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { canShowPath, usePracticeVisible } from "@/hooks/use-practice-visible";
import { useTheme } from "@/hooks/use-theme";
import { Button } from "@/components/ui/button";
import { RouteSkeleton } from "@/components/RouteSkeletons";

/**
 * Wraps a practice page (interviews, coding practice, assessments). Shows the page only while the
 * `education_practice_visible` switch is on, or `interview_practice_visible` for interviews. Otherwise a short notice. The page itself is not touched.
 */
export function PracticeGate({ children }: { children: ReactNode }) {
  const visible = usePracticeVisible();
  const { pathname } = useLocation();
  const { lang } = useTheme();
  const isAr = lang === "ar";

  if (visible === null) return <RouteSkeleton />;
  if (canShowPath(pathname, visible)) return <>{children}</>;

  return (
    <main className="container flex min-h-[50vh] flex-col items-center justify-center gap-4 py-16 text-center" data-testid="practice-hidden">
      <h1 className="text-h2 font-semibold">
        {isAr ? "هذه الصفحة غير متاحة الآن" : "This page is not available right now"}
      </h1>
      <p className="max-w-md text-body text-muted-foreground">
        {isAr
          ? "صفحات التدريب انتقلت إلى مكان آخر. ملفك وبياناتك كما هي."
          : "The practice pages are moving to another place. Your profile and your data are unchanged."}
      </p>
      <Button asChild>
        <Link to="/app/dashboard">{isAr ? "العودة إلى لوحة التحكم" : "Back to dashboard"}</Link>
      </Button>
    </main>
  );
}
