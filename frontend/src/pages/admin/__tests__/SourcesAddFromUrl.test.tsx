/** Add-from-URL wizard: check, preview, create paused; refusals shown in the user's language. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({ proposeSource: vi.fn(), createSourceFromUrl: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminSources", async (orig) => ({
  ...(await orig<typeof import("@/services/adminSources")>()),
  proposeSource: mocks.proposeSource, createSourceFromUrl: mocks.createSourceFromUrl,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { ApiError } from "@/services/client";
import SourcesAddFromUrl from "../modules/SourcesAddFromUrl";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

const proposal = {
  url: "https://acme.example.com/careers", final_url: "https://acme.example.com/careers", robots_allowed: true,
  platform: "lever", slug: "acme", board_url: "https://jobs.lever.co/acme", confidence: 0.99, found_in: "page_link",
  source_kind: "ats_board", jsonld_postings: 0, suggested_name: "acme.example.com", preview_total: 8,
  preview: [{ title: "Analyst", location: "Cairo", apply_url: "" }, { title: "Engineer", location: "", apply_url: "" }],
};

describe("SourcesAddFromUrl", () => {
  beforeEach(() => { mocks.proposeSource.mockReset(); mocks.createSourceFromUrl.mockReset(); mocks.lang = "en"; });

  it("shows detection and preview, then creates with a note and reason", async () => {
    mocks.proposeSource.mockResolvedValue(proposal);
    mocks.createSourceFromUrl.mockResolvedValue({ uuid: "s", name: "Acme" });
    wrap(<SourcesAddFromUrl onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText("Employer careers page address"), { target: { value: proposal.url } });
    fireEvent.click(screen.getByRole("button", { name: "Check address" }));
    expect(await screen.findByText("https://jobs.lever.co/acme")).toBeInTheDocument();
    expect(screen.getByTestId("wizard-preview")).toHaveTextContent("Analyst · Cairo");
    const create = screen.getByRole("button", { name: "Create paused source" });
    expect(create).toBeDisabled();
    fireEvent.change(screen.getByLabelText(/Compliance note/), { target: { value: "public board" } });
    fireEvent.change(screen.getByLabelText(/Reason for the audit log/), { target: { value: "new customer" } });
    fireEvent.click(create);
    await waitFor(() => expect(mocks.createSourceFromUrl).toHaveBeenCalledWith({
      url: proposal.url, name: "acme.example.com", platform: "lever", slug: "acme",
      compliance_note: "public board", reason: "new customer",
    }));
    expect(await screen.findByRole("status")).toHaveTextContent("Source created and paused");
  });

  it("shows the refusal text for an aggregator in Arabic", async () => {
    mocks.lang = "ar";
    mocks.proposeSource.mockRejectedValue(new ApiError("x", 400, { errors: { code: "aggregator_host" } }));
    wrap(<SourcesAddFromUrl onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(ar.adminSourceWizard.urlLabel), { target: { value: "https://www.indeed.com/x" } });
    fireEvent.click(screen.getByRole("button", { name: ar.adminSourceWizard.check }));
    expect(await screen.findByRole("alert")).toHaveTextContent(ar.adminSourceWizard.errors.aggregator_host);
  });

  it("has the same keys in en and ar", () => {
    expect(Object.keys(ar.adminSourceWizard).sort()).toEqual(Object.keys(en.adminSourceWizard).sort());
    expect(Object.keys(ar.adminSourceWizard.errors).sort()).toEqual(Object.keys(en.adminSourceWizard.errors).sort());
  });
});
