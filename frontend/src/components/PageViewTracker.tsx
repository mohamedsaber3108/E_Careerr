import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { track } from "@/lib/track";

/** One `page_view` per route change: the path only (no query, no hash). track() sends nothing without analytics consent. */
export function PageViewTracker() {
  const { pathname } = useLocation();
  useEffect(() => {
    track("page_view", { page: pathname.slice(0, 100) });
  }, [pathname]);
  return null;
}
