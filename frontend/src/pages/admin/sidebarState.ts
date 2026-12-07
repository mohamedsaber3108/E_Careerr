/** Viewports narrower than this (px) always start with the admin sidebar collapsed, so the 240px sidebar cannot push the page wider than the screen. */
export const NARROW_ADMIN_VIEWPORT = 768;

/** Initial collapsed state of the admin console sidebar: a saved "1" wins, and narrow screens default to collapsed. */
export function initialSidebarCollapsed(stored: string | null, viewportWidth: number): boolean {
  return stored === "1" || viewportWidth < NARROW_ADMIN_VIEWPORT;
}
