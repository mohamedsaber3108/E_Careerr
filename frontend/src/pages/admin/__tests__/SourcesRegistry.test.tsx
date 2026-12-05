/**
 * Spec 03 task 1: the Source console lists sources, sends the reason with every state change,
 * creates a source, and stops all scraping with a reason.
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listSources: vi.fn(), createSource: vi.fn(), editSource: vi.fn(), testSource: vi.fn(),
  sourceAction: vi.fn(), stopAll: vi.fn(), lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()),
  listSources: mocks.listSources, createSource: mocks.createSource, editSource: mocks.editSource,
  testSource: mocks.testSource, sourceAction: mocks.sourceAction, stopAll: mocks.stopAll,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import SourcesModule from "../modules/SourcesModule";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const row = {
  uuid: "u1", name: "Acme Careers", slug: "acme", url: "https://acme.example.com/jobs", domain: "acme.example.com",
  status: "active", source_kind: "careers_page", ats_platform: "", connector_version: "", permitted_scope: "",
  categories: [], locations: [], languages: [], max_jobs_per_run: null, max_jobs_per_day: null, max_jobs_per_week: null,
  schedule_cron: "0 */6 * * *", next_run_at: null, retry_max: 3, rate_limit_override: null, crawl_delay_seconds: null,
  country: "", region: "", notes: "", compliance_note: "", terms_review_status: "pending", legal_review_status: "not_required",
  last_run_at: null, last_run_status: "never", last_success_at: null, error_count: 0, last_error: "", robots_allowed: null,
};

describe("Sources console", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as any).mockReset());
    mocks.lang = "en";
    mocks.listSources.mockResolvedValue({ count: 1, page: 1, page_size: 25, results: [row] });
  });

  it("pauses a source with a reason", async () => {
    mocks.sourceAction.mockResolvedValue({});
    wrap(<SourcesModule />);
    expect(await screen.findByText("Acme Careers")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    const confirm = await screen.findAllByRole("button", { name: "Pause" });
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "too noisy" } });
    fireEvent.click(confirm[confirm.length - 1]);
    await waitFor(() => expect(mocks.sourceAction).toHaveBeenCalledWith("u1", "pause", "too noisy"));
  });

  it("creates a source from the form", async () => {
    mocks.createSource.mockResolvedValue(row);
    wrap(<SourcesModule />);
    await screen.findByText("Acme Careers");
    fireEvent.click(screen.getByRole("button", { name: "Add source" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Globex" } });
    fireEvent.change(screen.getByLabelText("Address (URL)"), { target: { value: "https://globex.example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.createSource).toHaveBeenCalled());
    expect(mocks.createSource.mock.calls[0][0]).toMatchObject({ name: "Globex", url: "https://globex.example.com" });
  });

  it("shows the test result", async () => {
    mocks.testSource.mockResolvedValue({ robots_allowed: true, jobs_found: 4, sample: [], error: "" });
    wrap(<SourcesModule />);
    await screen.findByText("Acme Careers");
    fireEvent.click(screen.getByRole("button", { name: "Test" }));
    expect(await screen.findByText(/robots: allowed · jobs: 4/)).toBeInTheDocument();
  });

  it("stop all asks for a reason and sends it", async () => {
    mocks.stopAll.mockResolvedValue({ scraping_enabled: false, revoked_tasks: 0 });
    wrap(<SourcesModule />);
    await screen.findByText("Acme Careers");
    fireEvent.click(screen.getByRole("button", { name: "Stop all scraping" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "incident 12" } });
    fireEvent.click(screen.getByRole("button", { name: "Stop all" }));
    await waitFor(() => expect(mocks.stopAll).toHaveBeenCalledWith("incident 12"));
    expect(await screen.findByText(/All scraping is stopped/)).toBeInTheDocument();
  });

  it("renders Arabic labels", async () => {
    mocks.lang = "ar";
    wrap(<SourcesModule />);
    expect(await screen.findByText("مصادر الجمع")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "إيقاف كل الجمع" })).toBeInTheDocument();
  });

  it("shows the permission message on 403", async () => {
    const { ApiError } = await import("@/services/client");
    mocks.listSources.mockRejectedValue(new ApiError("no", 403));
    wrap(<SourcesModule />);
    expect(await screen.findByText(/do not have permission/)).toBeInTheDocument();
  });
});
