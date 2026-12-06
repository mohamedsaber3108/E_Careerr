import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";

const mocks = vi.hoisted(() => ({
  listCompanyVerifications: vi.fn(),
  fetchJobs: vi.fn(),
  getPreferences: vi.fn(),
  savePreferences: vi.fn(),
  setTheme: vi.fn(),
  toggleLang: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminCompanies", () => ({
  listCompanyVerifications: mocks.listCompanyVerifications,
  decideCompanyVerification: vi.fn(),
  setCompanyActive: vi.fn(),
  getCompanyOverview: vi.fn(),
}));
vi.mock("@/services/jobs", () => ({ fetchJobs: mocks.fetchJobs }));
vi.mock("@/services/admin", () => ({
  adminDeleteJob: vi.fn(), adminPublishJob: vi.fn(), adminArchiveJob: vi.fn(), adminBulkModerateJobs: vi.fn(),
}));
vi.mock("@/services/adminPreferences", () => ({
  getPreferences: mocks.getPreferences, savePreferences: mocks.savePreferences,
}));
vi.mock("@/services/adminSavedViews", () => ({ listSavedViews: vi.fn().mockRejectedValue(new Error("off")) }));
vi.mock("@/hooks/use-toast", () => ({ useToast: () => ({ toast: vi.fn() }) }));
vi.mock("@/components/admin/AdminMotion", () => ({
  BulkActionsBar: () => null,
  AnimatedStatusBadge: ({ label }: { label: string }) => <span>{label}</span>,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({
    lang: mocks.lang, dir: "ltr", theme: "light", setTheme: mocks.setTheme, toggleLang: mocks.toggleLang,
  }),
}));

import CompaniesModule from "../modules/CompaniesModule";
import { AdminJobsTable } from "@/components/admin/AdminJobsTable";
import { ConnectionBanner, useConnection, useConsolePreferences } from "../consoleState";

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const row = (n: number) => ({
  id: n, state: "pending", company: { id: n, uuid: `u${n}`, name: `Acme ${n}`, domain: "", website: "", is_active: true },
  employer: { user_id: n, email: `hr${n}@acme.test`, job_title: "HR" }, domain_email_match: null,
  requested_at: "2026-12-05T10:00:00Z", note: "", verified_at: null, verified_by: null, rejected_at: null, decision_note: "",
});

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && (m as ReturnType<typeof vi.fn>).mockReset?.());
  mocks.lang = "en";
});

describe("company queue uses the server for page, search and sort", () => {
  it("asks for page 2 and sends the search term", async () => {
    mocks.listCompanyVerifications.mockResolvedValue({ state: "pending", results: [row(1)], count: 40, page: 1, page_size: 25, total_pages: 2 });
    render(<QueryClientProvider client={client()}><CompaniesModule /></QueryClientProvider>);
    await screen.findByText("Acme 1");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(mocks.listCompanyVerifications).toHaveBeenLastCalledWith("pending", expect.objectContaining({ page: 2 })));
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "acme" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Search" })[0]);
    await waitFor(() => expect(mocks.listCompanyVerifications).toHaveBeenLastCalledWith("pending", expect.objectContaining({ page: 1, search: "acme" })));
  });
});

describe("jobs table uses the server for page, sort and search", () => {
  it("sends page, ordering and q to the jobs API", async () => {
    mocks.fetchJobs.mockResolvedValue({ results: [], count: 0, total_pages: 1, current_page: 1 });
    const { rerender } = render(<MemoryRouter><AdminJobsTable search="" /></MemoryRouter>);
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenCalledWith({ page: 1, page_size: 10, ordering: "-posted_at" }));
    rerender(<MemoryRouter><AdminJobsTable search="engineer" /></MemoryRouter>);
    await waitFor(() => expect(mocks.fetchJobs).toHaveBeenLastCalledWith({ page: 1, page_size: 10, ordering: "-posted_at", q: "engineer" }));
  });
});

function Shell({ onCollapse }: { onCollapse: (v: boolean) => void }) {
  const { choice, chooseTheme } = useConsolePreferences(onCollapse);
  return <button onClick={() => chooseTheme("dark")}>{`theme:${choice}`}</button>;
}

describe("console preferences", () => {
  it("loads the saved values on start and saves a change", async () => {
    mocks.getPreferences.mockResolvedValue({ language: "ar", theme: "dark", sidebar_collapsed: true });
    mocks.savePreferences.mockResolvedValue({});
    const onCollapse = vi.fn();
    render(<QueryClientProvider client={client()}><Shell onCollapse={onCollapse} /></QueryClientProvider>);
    await waitFor(() => expect(onCollapse).toHaveBeenCalledWith(true));
    expect(mocks.toggleLang).toHaveBeenCalledTimes(1);
    expect(mocks.setTheme).toHaveBeenCalledWith("dark");
    fireEvent.click(screen.getByRole("button"));
    await waitFor(() => expect(mocks.savePreferences).toHaveBeenCalledWith({ theme: "dark" }));
  });

  it("changes nothing on the server when the switch is off", async () => {
    mocks.getPreferences.mockRejectedValue(new Error("off"));
    render(<QueryClientProvider client={client()}><Shell onCollapse={vi.fn()} /></QueryClientProvider>);
    await waitFor(() => expect(mocks.getPreferences).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button"));
    expect(mocks.savePreferences).not.toHaveBeenCalled();
    expect(mocks.setTheme).toHaveBeenCalledWith("dark");
  });
});

function Conn() {
  const c = useConnection();
  return c.down ? <ConnectionBanner isAr={mocks.lang === "ar"} checking={c.checking} onRetry={c.retry} /> : <p>online</p>;
}

describe("connection banner", () => {
  afterEach(() => {
    Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
    window.dispatchEvent(new Event("online")); // React Query keeps its own online flag between tests
  });

  it("shows when the browser goes offline and clears on retry once back online", async () => {
    render(<QueryClientProvider client={client()}><Conn /></QueryClientProvider>);
    expect(screen.getByText("online")).toBeInTheDocument();
    await act(async () => { Object.defineProperty(window.navigator, "onLine", { value: false, configurable: true }); window.dispatchEvent(new Event("offline")); });
    expect(await screen.findByRole("alert")).toHaveTextContent("Connection lost");
    Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(screen.getByText("online")).toBeInTheDocument());
  });

  it("shows when a request fails with a network error, in Arabic", async () => {
    mocks.lang = "ar";
    function Probe() {
      useQuery({ queryKey: ["probe"], queryFn: () => Promise.reject(new TypeError("Failed to fetch")), retry: false });
      return <Conn />;
    }
    render(<QueryClientProvider client={client()}><Probe /></QueryClientProvider>);
    await act(async () => { await new Promise((r) => setTimeout(r, 30)); });
    expect(await screen.findByRole("alert")).toHaveTextContent("انقطع الاتصال");
  });
});
