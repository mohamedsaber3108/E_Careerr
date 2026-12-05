import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listCompanyVerifications: vi.fn(),
  decideCompanyVerification: vi.fn(),
  setCompanyActive: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminCompanies", () => ({
  listCompanyVerifications: mocks.listCompanyVerifications,
  decideCompanyVerification: mocks.decideCompanyVerification,
  setCompanyActive: mocks.setCompanyActive,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import CompaniesModule from "../modules/CompaniesModule";

const row = {
  id: 3, state: "pending",
  company: { uuid: "u-1", name: "Acme", domain: "acme.test", website: "", is_active: true },
  employer: { user_id: 5, email: "hr@acme.test", job_title: "HR" },
  domain_email_match: true, requested_at: "2026-12-05T10:00:00Z", note: "please",
  verified_at: null, verified_by: null, rejected_at: null, decision_note: "",
};

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CompaniesModule /></QueryClientProvider>);

describe("CompaniesModule", () => {
  beforeEach(() => {
    mocks.listCompanyVerifications.mockReset();
    mocks.decideCompanyVerification.mockReset();
    mocks.setCompanyActive.mockReset();
    mocks.lang = "en";
  });

  it("approves a pending request with the reason", async () => {
    mocks.listCompanyVerifications.mockResolvedValue({ state: "pending", results: [row] });
    mocks.decideCompanyVerification.mockResolvedValue({ ...row, state: "verified" });
    wrap();
    expect(await screen.findByText("Acme")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "documents checked" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.decideCompanyVerification).toHaveBeenCalledWith(3, "approve", "documents checked"));
  });

  it("shows the empty state in Arabic", async () => {
    mocks.lang = "ar";
    mocks.listCompanyVerifications.mockResolvedValue({ state: "pending", results: [] });
    wrap();
    expect(await screen.findByText("لا توجد طلبات.")).toBeInTheDocument();
  });
});
