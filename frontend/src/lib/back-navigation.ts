/** Back navigation rules (CAR-FE-01). One place, used by BackButton. */

/** True when there is an earlier page of THIS app in history. */
export function hasInAppHistory(key: string): boolean {
  if (key === "default") return false; // first entry of the session (deep link)
  // In a real browser, react-router stores the entry index in history.state.
  // idx 0 means we are on the first entry (e.g. deep link then login redirect).
  const idx = typeof window !== "undefined" ? window.history.state?.idx : undefined;
  return typeof idx === "number" ? idx > 0 : true;
}

/** Sensible parent page when there is no in-app history. */
export function parentRoute(pathname: string): string {
  if (pathname.startsWith("/app/employer/")) return "/app/employer/dashboard";
  if (pathname.startsWith("/admin/")) return "/admin/"; // BackButton hands this to the SPA route that loads the Django admin
  if (pathname.startsWith("/legal/")) return "/legal";
  if (/^\/app\/jobs\/[^/]+/.test(pathname)) return "/app/jobs";
  if (/^\/jobs\/[^/]+/.test(pathname)) return "/jobs";
  if (/^\/(app\/)?companies\/[^/]+/.test(pathname)) return "/app/companies";
  if (pathname.startsWith("/app/")) return "/app/dashboard";
  return "/";
}
