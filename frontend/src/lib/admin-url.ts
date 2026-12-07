/**
 * The Django admin at /admin/ is the only admin (owner order). The old React admin pages
 * (/admin, /admin/console, /admin/finance, /admin/legal, /admin/intelligence) are no longer
 * reachable: every link to them sends the browser to /admin/ with a full page load,
 * because /admin/ is served by Django, not by this single-page app.
 */
export const ADMIN_URL = "/admin/";

/** True for /admin and anything below it (not /admin-api). */
export function isAdminPath(path: string | null | undefined): boolean {
  return !!path && /^\/admin(?:[/?#]|$)/.test(path);
}

/** Full page load to the Django admin. */
export function goToAdmin(): void {
  window.location.assign(ADMIN_URL);
}

/** Use in place of navigate(): an admin destination loads the Django admin, anything else stays in the SPA. */
export function navigateOrAdmin(navigate: (to: string, opts?: { replace?: boolean }) => void, to: string): void {
  if (isAdminPath(to)) goToAdmin();
  else navigate(to, { replace: true });
}
