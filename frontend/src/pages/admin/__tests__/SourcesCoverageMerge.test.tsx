/** Coverage cards and company merge candidates in the sources console. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getCoverage: vi.fn(), listMergeCandidates: vi.fn(), mergeCompanies: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()),
  getCoverage: mocks.getCoverage, listMergeCandidates: mocks.listMergeCandidates, mergeCompanies: mocks.mergeCompanies,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import SourcesCoverage from "../modules/SourcesCoverage";
import SourcesMerge from "../modules/SourcesMerge";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const row = (n: number, share: number | null) => ({ active_jobs: n, verified_direct: 0, verified_share: share, new_7d: 2, active_sources: 1 });
const coverage = {
  generated_at: "2026-12-06T10:00:00Z",
  groups: [
    { group: "egypt", ...row(10, 0.5) }, { group: "gulf", ...row(4, null) },
    { group: "remote_global", ...row(3, 1) }, { group: "other", ...row(0, null) },
  ],
  countries: [{ country: "EG", ...row(10, 0.5) }, { country: "", ...row(1, 0) }],
};

describe("SourcesCoverage", () => {
  beforeEach(() => { Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset()); mocks.lang = "en"; });

  it("shows the four region groups and a row per country", async () => {
    mocks.getCoverage.mockResolvedValue(coverage);
    wrap(<SourcesCoverage />);
    expect(await screen.findAllByTestId("coverage-group")).toHaveLength(4);
    expect(screen.getByText("Gulf (SA, AE, QA, KW, BH, OM)")).toBeInTheDocument();
    expect(screen.getAllByTestId("coverage-country")).toHaveLength(2);
    expect(screen.getByText("Unknown country")).toBeInTheDocument();
    expect(screen.getAllByText("50%").length).toBeGreaterThan(0);
  });

  it("renders Arabic group names", async () => {
    mocks.lang = "ar";
    mocks.getCoverage.mockResolvedValue(coverage);
    wrap(<SourcesCoverage />);
    expect(await screen.findByText("مصر")).toBeInTheDocument();
  });
});

describe("SourcesMerge", () => {
  const cand = {
    keep: { uuid: "a", name: "Acme", slug: "acme", domain: "acme.com" },
    duplicate: { uuid: "b", name: "Acme Egypt", slug: "acme-egypt", domain: "acme.com" },
    reasons: [{ reason: "same_domain", value: "acme.com" }], keep_jobs: 3, duplicate_jobs: 1,
  };
  beforeEach(() => { mocks.lang = "en"; mocks.listMergeCandidates.mockReset(); mocks.mergeCompanies.mockReset(); });

  it("shows reasons and sends the merge with a reason", async () => {
    mocks.listMergeCandidates.mockResolvedValue({ results: [cand] });
    mocks.mergeCompanies.mockResolvedValue({ jobs_moved: 1 });
    wrap(<SourcesMerge />);
    expect(await screen.findByText(/Same website/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Merge into kept company" }));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "same employer" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Merge into kept company" }).pop()!);
    await waitFor(() => expect(mocks.mergeCompanies).toHaveBeenCalledWith("b", "a", "same employer"));
  });

  it("shows an empty state", async () => {
    mocks.listMergeCandidates.mockResolvedValue({ results: [] });
    wrap(<SourcesMerge />);
    expect(await screen.findByText("No duplicate candidates.")).toBeInTheDocument();
  });

  it("has the same i18n keys in en and ar", () => {
    for (const k of ["adminCoverage", "adminMerge"] as const) {
      expect(Object.keys(ar[k]).sort()).toEqual(Object.keys(en[k]).sort());
    }
    expect(Object.keys(ar.adminCoverage.group).sort()).toEqual(Object.keys(en.adminCoverage.group).sort());
    expect(Object.keys(ar.adminMerge.reasons).sort()).toEqual(Object.keys(en.adminMerge.reasons).sort());
  });
});
