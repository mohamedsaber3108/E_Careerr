import { describe, it, expect, vi, afterEach } from "vitest";
import { render } from "@testing-library/react";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import DjangoAdminRedirect from "@/components/DjangoAdminRedirect";

describe("DjangoAdminRedirect", () => {
  const original = window.location;
  afterEach(() => {
    Object.defineProperty(window, "location", { value: original, configurable: true });
  });

  it.each(["/admin", "/admin/console/users", "/admin/finance", "/admin/legal", "/admin/intelligence"])(
    "%s loads /admin/ with a full page load",
    (path) => {
      const assign = vi.fn();
      Object.defineProperty(window, "location", { value: { ...original, assign }, configurable: true });
      render(
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/admin/*" element={<DjangoAdminRedirect />} />
          </Routes>
        </MemoryRouter>,
      );
      expect(assign).toHaveBeenCalledWith("/admin/");
    },
  );
});
