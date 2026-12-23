/**
 * CompanyProfile: the Jobs tab must show its cards, not just the count.
 *
 * Regression: all cards sat in one whileInView StaggerContainer with
 * amount 0.1. With 100 cards the list is far taller than 10x the screen,
 * so the observer never fired and every card stayed at opacity 0.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import CompanyProfile from "../CompanyProfile";

const mocks = vi.hoisted(() => ({
  fetchJobs: vi.fn(),
  fetchCompanyBySlug: vi.fn(),
}));

vi.mock("@/services/jobs", () => ({
  fetchJobs: mocks.fetchJobs,
  fetchCompanyBySlug: mocks.fetchCompanyBySlug,
  fetchCompanyInsight: () => Promise.reject(new Error("off")),
}));

vi.mock("@/hooks/use-saved-jobs", () => ({
  useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }),
}));

vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: "en", dir: "ltr" }),
}));

vi.mock("@/hooks/use-seo", () => ({
  usePageMeta: vi.fn(),
}));

vi.mock("@/components/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

vi.mock("@/components/JobCard", () => ({
  JobCard: ({ job }: { job: { title: string } }) => <div>{job.title}</div>,
}));

const company = {
  id: 7,
  uuid: "c-7",
  name: "Databricks",
  slug: "databricks",
  logo_url: "",
  snippet: "",
  about: "",
  industry: "software",
  website: "",
  is_active: true,
  created_at: "2026-01-01T00:00:00Z",
};

const jobs = Array.from({ length: 100 }, (_, i) => ({
  id: i + 1,
  uuid: "j-" + (i + 1),
  title: "Role " + (i + 1),
  slug: "role-" + (i + 1),
  company_name: "Databricks",
  status: "active",
}));

describe("CompanyProfile jobs tab", () => {
  beforeEach(() => {
    mocks.fetchCompanyBySlug.mockResolvedValue(company);
    mocks.fetchJobs.mockResolvedValue({ count: 894, results: jobs });
  });

  it("renders all 100 cards visibly, not hidden at opacity 0", async () => {
    render(
      <MemoryRouter initialEntries={["/app/companies/databricks"]}>
        <Routes>
          <Route path="/app/companies/:id" element={<CompanyProfile />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Jobs (894)")).toBeInTheDocument();
    expect(screen.getByTestId("company-jobs-shown")).toHaveTextContent("Showing 100 of 894 jobs");
    expect(mocks.fetchJobs).toHaveBeenCalledWith({ company: "databricks", direct_only: true, page_size: 100 });

    const list = screen.getByTestId("company-jobs");
    expect(list.children).toHaveLength(100);

    const last = screen.getByText("Role 100");
    expect(last).toBeInTheDocument();
    const wrapper = last.parentElement as HTMLElement;
    expect(wrapper.style.opacity).not.toBe("0");
  });

  it("shows the server count and no 'showing' line when all jobs fit", async () => {
    mocks.fetchJobs.mockResolvedValue({ count: 2, results: jobs.slice(0, 2) });
    render(
      <MemoryRouter initialEntries={["/app/companies/databricks"]}>
        <Routes>
          <Route path="/app/companies/:id" element={<CompanyProfile />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("Jobs (2)")).toBeInTheDocument();
    expect(screen.queryByTestId("company-jobs-shown")).toBeNull();
    expect(screen.getByTestId("company-jobs").children).toHaveLength(2);
  });
});
