import { describe, it, expect, vi, afterEach } from "vitest";
import { isAdminPath, navigateOrAdmin, goToAdmin, ADMIN_URL } from "@/lib/admin-url";
import { parentRoute } from "@/lib/back-navigation";

describe("admin-url", () => {
  const original = window.location;
  afterEach(() => {
    Object.defineProperty(window, "location", { value: original, configurable: true });
  });

  function stubLocation() {
    const assign = vi.fn();
    Object.defineProperty(window, "location", { value: { ...original, assign }, configurable: true });
    return assign;
  }

  it("recognises admin paths but not admin-api or look-alikes", () => {
    expect(isAdminPath("/admin")).toBe(true);
    expect(isAdminPath("/admin/")).toBe(true);
    expect(isAdminPath("/admin/console/users?user=3")).toBe(true);
    expect(isAdminPath("/admin-api/me/")).toBe(false);
    expect(isAdminPath("/administrator")).toBe(false);
    expect(isAdminPath("/app/dashboard")).toBe(false);
    expect(isAdminPath(null)).toBe(false);
  });

  it("goToAdmin does a full page load to /admin/", () => {
    const assign = stubLocation();
    goToAdmin();
    expect(assign).toHaveBeenCalledWith(ADMIN_URL);
    expect(ADMIN_URL).toBe("/admin/");
  });

  it("navigateOrAdmin loads the Django admin for admin paths and uses the router otherwise", () => {
    const assign = stubLocation();
    const navigate = vi.fn();
    navigateOrAdmin(navigate, "/admin/console/approvals");
    expect(assign).toHaveBeenCalledWith("/admin/");
    expect(navigate).not.toHaveBeenCalled();
    navigateOrAdmin(navigate, "/app/dashboard");
    expect(navigate).toHaveBeenCalledWith("/app/dashboard", { replace: true });
  });

  it("the back button parent of an admin page is the Django admin", () => {
    expect(parentRoute("/admin/finance")).toBe("/admin/");
  });
});
