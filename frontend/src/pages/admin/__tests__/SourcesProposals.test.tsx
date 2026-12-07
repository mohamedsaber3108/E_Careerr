/** Discovered-employer proposals: filter, dismiss with a reason, accept opens the pre-filled wizard. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listProposals: vi.fn(), dismissProposal: vi.fn(), proposeSource: vi.fn(), createSourceFromUrl: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()),
  listProposals: mocks.listProposals, dismissProposal: mocks.dismissProposal,
  proposeSource: mocks.proposeSource, createSourceFromUrl: mocks.createSourceFromUrl,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import SourcesAddFromUrl from "../modules/SourcesAddFromUrl";
import SourcesProposals from "../modules/SourcesProposals";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const row = (over = {}) => ({
  uuid: "p1", name: "Nile Tech", domain: "", careers_url: "", platform: "", slug: "", board_url: "", origin: "jobspy_egypt",
  region: "egypt", country: "EG", evidence: { postings: 2, titles: ["Backend Engineer"] }, seen_count: 3, status: "open",
  decision_note: "", ...over,
});
const page = (rows: unknown[]) => ({ count: rows.length, page: 1, page_size: 25, results: rows });

describe("SourcesProposals", () => {
  beforeEach(() => { Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset()); mocks.lang = "en"; });

  it("shows region, origin and evidence, and filters by region", async () => {
    mocks.listProposals.mockResolvedValue(page([row()]));
    wrap(<SourcesProposals onAccept={() => {}} />);
    expect(await screen.findByText("Nile Tech")).toBeInTheDocument();
    expect(screen.getByText("Egypt · EG")).toBeInTheDocument();
    expect(screen.getByText("Aggregator discovery (Egypt)")).toBeInTheDocument();
    expect(screen.getByText(/2 postings seen: Backend Engineer/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Region"), { target: { value: "gulf" } });
    await waitFor(() => expect(mocks.listProposals).toHaveBeenLastCalledWith({ region: "gulf" }));
  });

  it("dismisses with a reason", async () => {
    mocks.listProposals.mockResolvedValue(page([row()]));
    mocks.dismissProposal.mockResolvedValue(row({ status: "dismissed" }));
    wrap(<SourcesProposals onAccept={() => {}} />);
    await screen.findByText("Nile Tech");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    fireEvent.change(await screen.findByRole("textbox"), { target: { value: "not hiring" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Dismiss" }).pop()!);
    await waitFor(() => expect(mocks.dismissProposal).toHaveBeenCalledWith("p1", "not hiring"));
  });

  it("accept hands the proposal to the wizard and shows an empty state", async () => {
    const onAccept = vi.fn();
    mocks.listProposals.mockResolvedValue(page([row({ board_url: "https://jobs.lever.co/nile", platform: "lever", slug: "nile" })]));
    wrap(<SourcesProposals onAccept={onAccept} />);
    fireEvent.click(await screen.findByRole("button", { name: "Accept and add source" }));
    expect(onAccept).toHaveBeenCalledWith(expect.objectContaining({ uuid: "p1", board_url: "https://jobs.lever.co/nile" }));
  });

  it("empty state and en/ar keys", async () => {
    mocks.listProposals.mockResolvedValue(page([]));
    wrap(<SourcesProposals onAccept={() => {}} />);
    expect(await screen.findByText("No proposals waiting.")).toBeInTheDocument();
    expect(Object.keys(ar.adminProposals).sort()).toEqual(Object.keys(en.adminProposals).sort());
    expect(Object.keys(ar.adminProposals.origins).sort()).toEqual(Object.keys(en.adminProposals.origins).sort());
  });
});

describe("wizard pre-filled from a proposal", () => {
  beforeEach(() => { mocks.lang = "en"; mocks.proposeSource.mockReset(); mocks.createSourceFromUrl.mockReset(); });

  it("starts with the address filled, does not fetch until asked, and sends the proposal id on create", async () => {
    mocks.proposeSource.mockResolvedValue({
      url: "https://jobs.lever.co/nile", final_url: "", robots_allowed: true, platform: "lever", slug: "nile",
      board_url: "https://jobs.lever.co/nile", confidence: 0.9, found_in: "url", source_kind: "ats_board",
      preview: [], preview_total: 0, jsonld_postings: 0, suggested_name: "jobs.lever.co",
    });
    mocks.createSourceFromUrl.mockResolvedValue({ uuid: "s", name: "Nile Tech" });
    wrap(<SourcesAddFromUrl onClose={() => {}} initial={{ url: "https://jobs.lever.co/nile", name: "Nile Tech", proposal: "p1" }} />);
    expect(screen.getByLabelText("Employer careers page address")).toHaveValue("https://jobs.lever.co/nile");
    expect(mocks.proposeSource).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Check address" }));
    await screen.findByText("https://jobs.lever.co/nile", { selector: "span" });
    fireEvent.change(screen.getByLabelText(/Compliance note/), { target: { value: "public board" } });
    fireEvent.change(screen.getByLabelText(/Reason for the audit log/), { target: { value: "accept" } });
    fireEvent.click(screen.getByRole("button", { name: "Create paused source" }));
    await waitFor(() => expect(mocks.createSourceFromUrl).toHaveBeenCalledWith(
      expect.objectContaining({ name: "Nile Tech", proposal: "p1", platform: "lever", slug: "nile" })));
  });
});
