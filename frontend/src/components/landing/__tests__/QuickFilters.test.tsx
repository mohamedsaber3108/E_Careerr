/**
 * CAR-009: "Internships" and "Entry Level" must not open the same filter.
 */
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: true }) }));

import { QuickFilters } from "../QuickFilters";

describe("QuickFilters", () => {
  it("sends Internships to the employment type filter, not to entry level", () => {
    render(
      <MemoryRouter>
        <QuickFilters />
      </MemoryRouter>,
    );
    const internships = screen.getByRole("link", { name: /Internships/ });
    const entry = screen.getByRole("link", { name: /Entry Level/ });
    expect(internships.getAttribute("href")).toBe("/app/jobs?employmentType=internship");
    expect(entry.getAttribute("href")).toBe("/app/jobs?experienceLevel=entry");
    expect(internships.getAttribute("href")).not.toBe(entry.getAttribute("href"));
  });
});
