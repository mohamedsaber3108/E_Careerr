/**
 * Spec 14 T7: one render-and-primary-action test for each employer page that had no test.
 * Each page: renders with real-shaped data, its main action calls the right service, and a 404 from the
 * profile API (no employer account yet) sends the user to /app/employer/register.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const s = vi.hoisted(() => ({
  getEmployerProfile: vi.fn(), getJobPostings: vi.fn(), getApplications: vi.fn(),
  shortlistApplication: vi.fn(), rejectApplication: vi.fn(), updateApplicationStatus: vi.fn(),
  getManagedCompany: vi.fn(), updateManagedCompany: vi.fn(), getEmployerAnalytics: vi.fn(),
  listTeamMembers: vi.fn(), inviteTeamMember: vi.fn(), updateTeamMemberRole: vi.fn(), removeTeamMember: vi.fn(),
  listTalentPools: vi.fn(), createTalentPool: vi.fn(), deleteTalentPool: vi.fn(), getTalentPoolDetail: vi.fn(),
  removeCandidateFromPool: vi.fn(), listRankings: vi.fn(), rankCandidates: vi.fn(),
  createEmployerProfile: vi.fn(), searchCompanies: vi.fn(), createCompany: vi.fn(),
  refreshUser: vi.fn(), toast: vi.fn(),
}));

vi.mock("@/services/employer", async (orig) => ({ ...(await orig<object>()), ...s }));
vi.mock("../../../services/employer", async (orig) => ({ ...(await orig<object>()), ...s }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: s.toast }) }));
vi.mock("@/hooks/use-auth", () => ({ useAuth: () => ({ refreshUser: s.refreshUser, user: { role: "employer" } }) }));
vi.mock("@/components/shells/AppShell", () => ({ AppShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import Applicants from "../Applicants";
import CompanySettings from "../CompanySettings";
import EmployerAnalytics from "../EmployerAnalytics";
import EmployerRegister from "../EmployerRegister";
import TalentPools from "../TalentPools";
import TalentSearch from "../TalentSearch";
import Team from "../Team";

const notFound = () => Promise.reject(Object.assign(new Error("nf"), { status: 404 }));

function renderAt(el: React.ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/page"]}>
        <Routes>
          <Route path="/page" element={el} />
          <Route path="/app/employer/register" element={<div>register page</div>} />
          <Route path="/app/employer/dashboard" element={<div>employer dashboard</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const profile = { id: 1, is_verified: true, company: { id: 7, name: "Acme" } };

beforeEach(() => {
  Object.values(s).forEach((f) => f.mockReset());
  s.getEmployerProfile.mockResolvedValue(profile);
  s.getJobPostings.mockResolvedValue([{ id: 11, title: "Backend Engineer" }]);
  s.listTalentPools.mockResolvedValue([]);
});

describe("employer pages: no employer account yet goes to register", () => {
  it.each([
    ["Applicants", <Applicants key="a" />, () => s.getEmployerProfile.mockImplementation(notFound)],
    ["CompanySettings", <CompanySettings key="c" />, () => s.getManagedCompany.mockImplementation(notFound)],
    ["EmployerAnalytics", <EmployerAnalytics key="e" />, () => s.getEmployerAnalytics.mockImplementation(notFound)],
    ["TalentPools", <TalentPools key="t" />, () => s.getEmployerProfile.mockImplementation(notFound)],
    ["Team", <Team key="m" />, () => s.listTeamMembers.mockImplementation(notFound)],
  ])("%s", async (_name, el, arrange) => {
    arrange();
    renderAt(el);
    expect(await screen.findByText("register page")).toBeInTheDocument();
  });
});

describe("employer pages: render and primary action", () => {
  it("Applicants: lists an applicant and shortlists them", async () => {
    s.getApplications.mockResolvedValue([{
      id: 5, user_name: "Mona Ali", user_email: "m@example.com", status: "applied", status_display: "Applied",
      job_title: "Backend Engineer", applied_at: "2026-12-01T10:00:00Z", user_profile: null, cv_url: "",
    }]);
    s.shortlistApplication.mockResolvedValue({});
    renderAt(<Applicants />);
    expect(await screen.findByRole("heading", { name: "Applicants" })).toBeInTheDocument();
    expect(await screen.findByText("Mona Ali")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Shortlist$/ }));
    await waitFor(() => expect(s.shortlistApplication).toHaveBeenCalledWith(5));
  });

  it("Applicants: an unverified company sees the pending message, not the list", async () => {
    s.getEmployerProfile.mockResolvedValue({ ...profile, is_verified: false });
    renderAt(<Applicants />);
    expect(await screen.findByText("Verification pending")).toBeInTheDocument();
    expect(s.getApplications).not.toHaveBeenCalled();
  });

  it("CompanySettings: loads the company and saves", async () => {
    s.getManagedCompany.mockResolvedValue({ id: 7, name: "Acme", org_type: "business", is_verified: true, about: "" });
    s.updateManagedCompany.mockResolvedValue({ id: 7, name: "Acme" });
    renderAt(<CompanySettings />);
    expect(await screen.findByRole("heading", { name: "Company Profile" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Save changes/ }));
    await waitFor(() => expect(s.updateManagedCompany).toHaveBeenCalledTimes(1));
    expect(s.updateManagedCompany.mock.calls[0][0]).toMatchObject({ name: "Acme" });
  });

  it("EmployerAnalytics: shows real totals and switches the window", async () => {
    s.getEmployerAnalytics.mockResolvedValue({
      window_days: 30, totals: { jobs: 2, published_jobs: 2, applications: 9, views: 40, clicks: 12 },
      funnel: { applied: 5, viewed: 2, shortlisted: 1, rejected: 1, total: 9 },
      applications_over_time: [{ date: "2026-12-01", count: 3 }], top_jobs: [],
    });
    renderAt(<EmployerAnalytics />);
    expect(await screen.findByRole("heading", { name: "Hiring Analytics" })).toBeInTheDocument();
    expect(screen.getByText("Total Applicants")).toBeInTheDocument();
    expect(screen.getByText("9")).toBeInTheDocument();   // applications total from the API
    expect(screen.getByText("40")).toBeInTheDocument();  // views total from the API
    expect(screen.getByText("No job data yet.")).toBeInTheDocument();
    expect(s.getEmployerAnalytics).toHaveBeenCalledWith(30);
    fireEvent.click(screen.getByRole("button", { name: "7d" }));
    await waitFor(() => expect(s.getEmployerAnalytics).toHaveBeenCalledWith(7));
  });

  it("Team: lists members and invites by email", async () => {
    s.listTeamMembers.mockResolvedValue([
      { id: 1, role: "owner", role_display: "Owner", user_name: "Owner One", user_email: "o@example.com", is_active: true, is_pending: false },
    ]);
    s.inviteTeamMember.mockResolvedValue({ pending_registration: true });
    renderAt(<Team />);
    expect(await screen.findByRole("heading", { name: "Team" })).toBeInTheDocument();
    expect(screen.getByText("Owner One")).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("Email address"), { target: { value: "new@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: /^Invite$/ }));
    await waitFor(() => expect(s.inviteTeamMember).toHaveBeenCalledWith("new@example.com", "recruiter"));
  });

  it("TalentPools: empty state, then creates a pool", async () => {
    s.createTalentPool.mockResolvedValue({ id: 3, name: "Backend" });
    renderAt(<TalentPools />);
    expect(await screen.findByRole("heading", { name: "Talent Pools" })).toBeInTheDocument();
    expect(await screen.findByText("No pools yet. Create your first talent pool.")).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /New Pool/ })[0]);
    fireEvent.change(screen.getByPlaceholderText("Pool name *"), { target: { value: "Backend" } });
    fireEvent.click(screen.getByRole("button", { name: /^Create$/ }));
    await waitFor(() => expect(s.createTalentPool).toHaveBeenCalledWith({ name: "Backend", description: undefined }));
  });

  it("TalentSearch: renders and creates a pool", async () => {
    s.createTalentPool.mockResolvedValue({ id: 4, name: "Data" });
    renderAt(<TalentSearch />);
    expect(await screen.findByRole("heading", { name: "talentSearch.title" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /talentUi.newPool/ }));
    fireEvent.change(screen.getByPlaceholderText("talentUi.poolNamePh"), { target: { value: "Data" } });
    fireEvent.click(screen.getByRole("button", { name: "talentUi.create" }));
    await waitFor(() => expect(s.createTalentPool).toHaveBeenCalledWith({ name: "Data" }));
  });

  it("EmployerRegister: find a company, create the employer profile, refresh the role, go to the dashboard", async () => {
    s.searchCompanies.mockResolvedValue({ companies: [{ id: 7, name: "Acme", website: "acme.example", industry: "tech" }] });
    s.createEmployerProfile.mockResolvedValue({ id: 1 });
    s.refreshUser.mockResolvedValue(undefined);
    renderAt(<EmployerRegister />);
    expect(screen.getByRole("heading", { name: "employerRegister.title" })).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText("employerReg.searchPh"), { target: { value: "Ac" } });
    await waitFor(() => expect(s.searchCompanies.mock.calls[0]?.[0]).toBe("Ac"));
    fireEvent.click(await screen.findByRole("button", { name: /Acme/ }));
    fireEvent.change(screen.getByPlaceholderText("employerReg.phJobTitle"), { target: { value: "HR Lead" } });
    fireEvent.click(screen.getByRole("button", { name: /employerReg.createAccount/ }));
    await waitFor(() => expect(s.createEmployerProfile).toHaveBeenCalled());
    expect(s.createEmployerProfile.mock.calls[0][0]).toMatchObject({ company_id: 7, job_title: "HR Lead" });
    expect(await screen.findByText("employer dashboard")).toBeInTheDocument();
    expect(s.refreshUser).toHaveBeenCalled(); // role re-read before the employer route guard
  });
});
