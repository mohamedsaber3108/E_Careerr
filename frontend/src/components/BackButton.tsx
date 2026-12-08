import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { hasInAppHistory, parentRoute } from "@/lib/back-navigation";
import { navigateOrAdmin } from "@/lib/admin-url";

/** Shared Back logic: previous in-app page, else the parent route. */
export function useBack(fallback?: string) {
  const navigate = useNavigate();
  const location = useLocation();
  return useCallback(() => {
    if (hasInAppHistory(location.key)) navigate(-1);
    else navigateOrAdmin(navigate, fallback ?? parentRoute(location.pathname));
  }, [navigate, location.key, location.pathname, fallback]);
}

interface BackButtonProps {
  /** Page to open when there is no in-app history. Default: parent route. */
  fallback?: string;
  label?: string;
  className?: string;
}

/** The only Back button. Use it instead of <Link to="...">Back</Link>. */
export function BackButton({ fallback, label, className }: BackButtonProps) {
  const back = useBack(fallback);
  const isAr = typeof document !== "undefined" && document.documentElement.lang.startsWith("ar");
  return (
    <Button type="button" variant="ghost" size="sm" onClick={back} className={cn("gap-1.5", className)}>
      {/* rtl:rotate-180 flips the arrow in Arabic */}
      <ArrowLeft className="h-3.5 w-3.5 rtl:rotate-180" aria-hidden="true" />
      {label ?? (isAr ? "رجوع" : "Back")}
    </Button>
  );
}
