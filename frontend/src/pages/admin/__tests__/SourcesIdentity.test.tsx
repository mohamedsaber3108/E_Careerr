/** Spec 03 task 9/10: identity review queue and per-source health cards. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listIdentityConflicts: vi.fn(), resolveIdentityConflict: vi.fn(), getSourceHealth: vi.fn(), listPendingReview: vi.fn(), decidePendingReview: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()),
  listIdentityConflicts: mocks.listIdentityConflicts,
  resolveIdentityConflict: mocks.resolveIdentityConflict,
  getSourceHealth: mocks.getSourceHealth,
  listPendingReview: mocks.listPendingReview,
  decidePendingReview: mocks.decidePendingReview,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SourcesHealth from "../modules/SourcesHealth";
import SourcesIdentity from "../modules/SourcesIdentity";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const conflict = {
  uuid: "c1", platform: "lever", tenant_slug: "acme-eg", reason: "domain_vs_name", status: "open",
  created_at: "2026-12-01T10:00:00Z", resolved_note: "",
  company: { uuid: "a", name: "Acme", slug: "acme", domain: "acme.com" },
  other_company: { uuid: "b", name: "Acme Egypt", slug: "acme-egypt", domain: "acme.eg" },
};

describe("SourcesIdentity", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset());
    mocks.lang = "en";
  });

  it("shows both companies and sends the link decision with a reason", async () => {
    mocks.listIdentityConflicts.mockResolvedValue({ count: 1, page: 1, page_size: 25, results: [conflict] });
    mocks.resolveIdentityConflict.mockResolvedValue({ ...conflict, status: "linked" });
    wrap(<SourcesIdentity />);
    expect(await screen.findByText("Acme Egypt")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Same employer (link)" }));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "same firm" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Same employer (link)" }).pop()!);
    await waitFor(() => expect(mocks.resolveIdentityConflict).toHaveBeenCalledWith("c1", "link", "same firm"));
  });

  it("shows an empty state", async () => {
    mocks.listIdentityConflicts.mockResolvedValue({ count: 0, page: 1, page_size: 25, results: [] });
    wrap(<SourcesIdentity />);
    expect(await screen.findByText("No conflicts waiting.")).toBeInTheDocument();
  });
});

describe("SourcesHealth", () => {
  it("renders freshness, yield and verified-link rate per source", async () => {
    mocks.lang = "en";
    mocks.getSourceHealth.mockResolvedValue({ days: 7, results: [
      { uuid: "s1", name: "Acme Careers", status: "active", freshness_hours: 6, runs: 2, failed_runs: 1, fetched: 60,
        new_jobs: 10, yield_per_run: 5, verified_link_rate: 0.8 },
      { uuid: "s2", name: "Idle", status: "active", freshness_hours: null, runs: 0, failed_runs: 0, fetched: 0,
        new_jobs: 0, yield_per_run: null, verified_link_rate: null },
    ] });
    wrap(<SourcesHealth />);
    expect(await screen.findByText("Last success: 6 h")).toBeInTheDocument();
    expect(screen.getByText("Verified links: 80%")).toBeInTheDocument();
    expect(screen.getByText("Yield per run: 5")).toBeInTheDocument();
    expect(screen.getByText("Verified links: —")).toBeInTheDocument();
  });
});

import SourcesPendingReview from "../modules/SourcesPendingReview";

describe("SourcesPendingReview", () => {
  it("lists held candidates and sends an accept with a reason", async () => {
    mocks.lang = "en";
    mocks.listPendingReview.mockResolvedValue({ count: 1, page: 1, page_size: 25, results: [
      { uuid: "j1", title: "Backend Dev", company: "Acme", location: "Cairo", source_url: "", candidate_url: "https://jobs.lever.co/acme/9", confidence: 0.6, method: "ats_board" },
    ] });
    mocks.decidePendingReview.mockResolvedValue({ uuid: "j1", quality_state: "needs_verification" });
    wrap(<SourcesPendingReview />);
    expect(await screen.findByText("https://jobs.lever.co/acme/9")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Accept link" }));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "board matches" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Accept link" }).pop()!);
    await waitFor(() => expect(mocks.decidePendingReview).toHaveBeenCalledWith("j1", "accept", "board matches"));
  });

  it("stays hidden when the switch is off (request refused)", async () => {
    mocks.listPendingReview.mockRejectedValue(new Error("403"));
    const { container } = wrap(<SourcesPendingReview />);
    await waitFor(() => expect(mocks.listPendingReview).toHaveBeenCalled());
    await waitFor(() => expect(container.textContent).toBe(""));
  });
});

describe("SourcesIdentity undo", () => {
  it("offers an undo for linked conflicts and sends unlink", async () => {
    mocks.lang = "en";
    mocks.listIdentityConflicts.mockImplementation(async (st: string) => ({
      count: 1, page: 1, page_size: 25, results: st === "linked" ? [{ ...conflict, status: "linked" }] : [],
    }));
    mocks.resolveIdentityConflict.mockResolvedValue({ ...conflict, status: "open" });
    wrap(<SourcesIdentity />);
    expect(await screen.findByTestId("linked-row")).toHaveTextContent("Acme Egypt → Acme");
    fireEvent.click(screen.getByRole("button", { name: "Undo link" }));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "mistake" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Undo link" }).pop()!);
    await waitFor(() => expect(mocks.resolveIdentityConflict).toHaveBeenCalledWith("c1", "unlink", "mistake"));
  });
});
