/** Jobs list filters: country (Egypt and the Gulf first), remote, posted within, direct apply only (default on). */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import axe from "axe-core";
import Jobs, { COUNTRY_CODES } from "../Jobs";

const mocks = vi.hoisted(() => ({ fetchJobs: vi.fn(), fetchSources: vi.fn(), lang: "en" }));

vi.mock("@/services/jobs", () => ({ fetchJobs: mocks.fetchJobs, fetchGroupedJobs: vi.fn(), fetchSources: mocks.fetchSources }));
vi.mock("@/hooks/use-saved-jobs", () => ({ useSavedJobs: () => ({ isSaved: () => false, save: vi.fn(), remove: vi.fn() }) }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }) }));
vi.mock("@/hooks/use-seo", () => ({ usePageMeta: vi.fn() }));
vi.mock("@/hooks/use-job-seo", () => ({ useJobListSeo: vi.fn() }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ isAuthenticated: true, user: { id: 1 } }) }));
vi.mock("@/components/Layout", () => ({ Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main> }));
vi.mock("@/components/job-page/GroupedJobs", () => ({ GroupedJobs: () => null }));

function Loc() {
  const l = useLocation();
  return <output data-testid="url">{l.search}</output>;
}

function renderAt(url: string) {
  return render(
    <MemoryRouter initialEntries={[url]}>
      <Routes><Route path="/app/jobs" element={<><Jobs /><Loc /></>} /></Routes>
    </MemoryRouter>,
  );
}

const lastParams = () => mocks.fetchJobs.mock.calls[mocks.fetchJobs.mock.calls.length - 1][0];

describe("Jobs list filters", () => {
  beforeEach(() => {
    mocks.lang = "en";
    mocks.fetchJobs.mockReset();
    mocks.fetchJobs.mockResolvedValue({ count: 0, results: [] });
  });

  it("lists Egypt and the Gulf first", () => {
    expect(COUNTRY_CODES.slice(0, 7)).toEqual(["EG", "SA", "AE", "QA", "KW", "BH", "OM"]);
  });

  it("asks the server for direct-apply jobs by default", async () => {
    renderAt("/app/jobs");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams()).toMatchObject({ direct_only: true });
    expect(screen.getAllByRole("checkbox", { name: "Direct apply only" })[0]).toBeChecked();
  });

  it("reads country, posted and remote from the URL and sends them as server params", async () => {
    renderAt("/app/jobs?country=SA&posted=7&locationType=remote&experienceLevel=senior");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams()).toMatchObject({ country: "SA", posted_within: 7, work_mode: "remote", seniority: "senior", direct_only: true });
    expect(screen.getAllByRole("checkbox", { name: "Remote only" })[0]).toBeChecked();
    expect(screen.getAllByText("Saudi Arabia").length).toBeGreaterThan(0);
  });

  it("turning direct apply off keeps it in the URL as direct=0 and drops the param", async () => {
    renderAt("/app/jobs");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    fireEvent.click(screen.getAllByRole("checkbox", { name: "Direct apply only" })[0]);
    await waitFor(() => expect(screen.getByTestId("url").textContent).toContain("direct=0"));
    await waitFor(() => expect(lastParams().direct_only).toBeUndefined());
  });

  it("Clear all removes the search filters but keeps direct apply switched off", async () => {
    renderAt("/app/jobs?country=SA&direct=0");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    fireEvent.click(screen.getAllByRole("button", { name: /Clear all/ })[0]);
    await waitFor(() => expect(screen.getByTestId("url").textContent).not.toContain("country"));
    expect(screen.getByTestId("url").textContent).toContain("direct=0");
    await waitFor(() => expect(lastParams().direct_only).toBeUndefined());
  });

  it("keeps the sort order in the URL and sends it to the server", async () => {
    renderAt("/app/jobs?sort=salary-high");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams().ordering).toBe("-salary_max");
  });

  it("falls back to latest for an unknown sort value", async () => {
    renderAt("/app/jobs?sort=bogus");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams().ordering).toBe("-posted_at");
  });

  it("reads city, MENA remote and source from the URL and sends them as server params", async () => {
    mocks.fetchSources.mockResolvedValue([{ slug: "acme-ats", name: "Acme ATS" }]);
    renderAt("/app/jobs?city=dubai&menaRemote=1&source=acme-ats");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams()).toMatchObject({ city: "dubai", mena_remote: true, source: "acme-ats", direct_only: true });
    expect(screen.getAllByRole("checkbox", { name: /Remote, open to the Middle East and North Africa/ })[0]).toBeChecked();
    expect(screen.getAllByText("Dubai").length).toBeGreaterThan(0);
    await waitFor(() => expect(screen.getAllByText("Acme ATS").length).toBeGreaterThan(0));
  });

  it("drops an unknown city from the request and shows Arabic chips in RTL", async () => {
    mocks.lang = "ar";
    renderAt("/app/jobs?city=atlantis&menaRemote=1");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams().city).toBeUndefined();
    expect(screen.getAllByText("عن بعد ومتاحة لمنطقة الشرق الأوسط وشمال أفريقيا").length).toBeGreaterThan(0);
  });

  it("shows no chip for a source slug the API does not list", async () => {
    mocks.fetchSources.mockResolvedValue([{ slug: "acme-ats", name: "Acme ATS" }]);
    renderAt("/app/jobs?source=ghost");
    await waitFor(() => expect(mocks.fetchSources).toHaveBeenCalled());
    await waitFor(() => expect(screen.getAllByText("Source").length).toBeGreaterThan(0));
    expect(screen.queryByText("ghost")).toBeNull();
  });

  it("hides the source menu and ignores the source param in Arabic", async () => {
    mocks.lang = "ar";
    mocks.fetchSources.mockResolvedValue([{ slug: "acme-ats", name: "Acme ATS" }]);
    renderAt("/app/jobs?source=acme-ats");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    await waitFor(() => expect(mocks.fetchSources).toHaveBeenCalled());
    expect(lastParams().source).toBeUndefined();
    expect(screen.queryByText("المصدر")).toBeNull();
    expect(screen.queryByText("Acme ATS")).toBeNull();
  });

  it("removing the MENA remote chip clears it from the URL", async () => {
    renderAt("/app/jobs?menaRemote=1");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    fireEvent.click(screen.getAllByRole("checkbox", { name: /Remote, open to the Middle East and North Africa/ })[0]);
    await waitFor(() => expect(screen.getByTestId("url").textContent).not.toContain("menaRemote"));
    await waitFor(() => expect(lastParams().mena_remote).toBeUndefined());
  });

  it("ignores a posted value outside 1, 7 and 30", async () => {
    renderAt("/app/jobs?posted=999");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    expect(lastParams().posted_within).toBeUndefined();
  });

  it.each(["en", "ar"])("has no axe violations on the filters (%s)", async (lang) => {
    mocks.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    const { container } = renderAt("/app/jobs?country=EG");
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalled());
    if (lang === "ar") expect(screen.getAllByText("التقديم المباشر فقط").length).toBeGreaterThan(0);
    const res = await axe.run(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
    expect(res.violations.map((v) => `${v.id}: ${v.nodes[0]?.html.slice(0, 80)}`)).toEqual([]);
  });
});
