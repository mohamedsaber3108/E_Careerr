/** Company page: snapshot, verified badge, direct-apply jobs, Organization JSON-LD only when verified, axe en/ar. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import axe from "axe-core";
import CompanyProfile from "../CompanyProfile";
import { ApiError } from "@/services/client";
import { buildOrganizationJsonLd } from "@/lib/job-seo";

const mocks = vi.hoisted(() => ({ fetchJobs: vi.fn(), fetchCompanyBySlug: vi.fn(), lang: "en" }));

vi.mock("@/services/jobs", () => ({ fetchJobs: mocks.fetchJobs, fetchCompanyBySlug: mocks.fetchCompanyBySlug, fetchCompanyInsight: () => Promise.reject(new Error("off")) }));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/components/JobCard", () => ({ JobCard: ({ job }: { job: { title: string } }) => <div>{job.title}</div> }));

const COMPANY = {
  id: 7, uuid: "c-7", name: "Acme", slug: "acme", logo_url: "https://cdn.example/acme.png", snippet: "Payments.",
  about: "", industry: "fintech", website: "https://acme.example", is_active: true, size: "51-200", is_verified: true,
};

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/companies/acme"]}>
      <Routes><Route path="/companies/:id" element={<CompanyProfile />} /></Routes>
    </MemoryRouter>,
  );
}

const ld = () => document.head.querySelector("script#company-jsonld");

describe("company page", () => {
  beforeEach(() => {
    mocks.lang = "en";
    mocks.fetchCompanyBySlug.mockReset();
    mocks.fetchJobs.mockReset();
    mocks.fetchJobs.mockResolvedValue({ count: 1, results: [{ id: 1, title: "Backend Engineer", slug: "b" }] });
  });
  afterEach(() => { document.head.innerHTML = ""; });

  it("shows the snapshot with size, industry and the verified badge, and lists direct-apply jobs only", async () => {
    mocks.fetchCompanyBySlug.mockResolvedValue(COMPANY);
    renderPage();
    expect(await screen.findByRole("heading", { level: 1, name: "Acme" })).toBeInTheDocument();
    expect(screen.getByTestId("company-verified")).toHaveTextContent("Verified company");
    expect(screen.getByText("51-200 employees")).toBeInTheDocument();
    expect(screen.getByText("fintech")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Acme" })).toHaveAttribute("width", "80");
    expect(mocks.fetchJobs).toHaveBeenCalledWith({ company: "acme", direct_only: true, page_size: 100 });
    expect(screen.getByText("Backend Engineer")).toBeInTheDocument();
  });

  it("emits Organization JSON-LD for a verified company only", async () => {
    mocks.fetchCompanyBySlug.mockResolvedValue(COMPANY);
    const first = renderPage();
    await screen.findByRole("heading", { level: 1, name: "Acme" });
    const data = JSON.parse(ld()!.textContent!);
    expect(data["@type"]).toBe("Organization");
    expect(data.sameAs).toBe("https://acme.example");
    expect(document.head.querySelector('link[rel="canonical"]')!.getAttribute("href")).toMatch(/\/companies\/acme$/);
    first.unmount();
    expect(ld()).toBeNull();

    mocks.fetchCompanyBySlug.mockResolvedValue({ ...COMPANY, is_verified: false });
    renderPage();
    await screen.findByRole("heading", { level: 1, name: "Acme" });
    expect(ld()).toBeNull();
    expect(screen.queryByTestId("company-verified")).toBeNull();
  });

  it("never puts a job-board website in the Organization markup", () => {
    const out = buildOrganizationJsonLd({ ...COMPANY, website: "https://www.linkedin.com/company/acme" }, "https://jobs.usamif.com");
    expect(JSON.stringify(out)).not.toContain("linkedin.com");
  });

  it("shows not found for 404 and a retryable error otherwise", async () => {
    mocks.fetchCompanyBySlug.mockRejectedValueOnce(new ApiError("gone", 404));
    const first = renderPage();
    expect(await screen.findByText("Company not found")).toBeInTheDocument();
    first.unmount();
    mocks.fetchCompanyBySlug.mockRejectedValueOnce(new ApiError("down", 500));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load this company");
    mocks.fetchCompanyBySlug.mockResolvedValue(COMPANY);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Acme" })).toBeInTheDocument();
  });

  it.each(["en", "ar"])("has no axe violations and no physical left/right classes (%s)", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    mocks.fetchCompanyBySlug.mockResolvedValue(COMPANY);
    const { container } = renderPage();
    await screen.findByRole("heading", { level: 1, name: "Acme" });
    if (lang === "ar") expect(screen.getByText("شركة موثّقة")).toBeInTheDocument();
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`)).toEqual([]);
    expect(container.innerHTML).not.toMatch(/class="[^"]*\b(ml|mr|pl|pr|text-left|text-right)-/);
  });
});
