/** P02: search a user or company, then see the plan, each feature value, its source and usage. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const m = vi.hoisted(() => ({ searchPricingSubjects: vi.fn(), getSubjectSnapshot: vi.fn(), lang: "en" as "en" | "ar" }));
vi.mock("@/services/adminPricing", () => ({ searchPricingSubjects: m.searchPricingSubjects, getSubjectSnapshot: m.getSubjectSnapshot }));
vi.mock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: m.lang, dir: m.lang === "ar" ? "rtl" : "ltr" }) }));

import SubjectTab from "../modules/SubjectTab";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><SubjectTab /></QueryClientProvider>);

beforeEach(() => {
  Object.values(m).forEach((f) => typeof f === "function" && (f as any).mockReset());
  m.lang = "en";
  m.searchPricingSubjects.mockResolvedValue({ type: "user", results: [{ id: "7", label: "ali@example.test" }] });
  m.getSubjectSnapshot.mockResolvedValue({
    subject: { type: "user", id: "7" }, plan: "individual-pro", enforced: false,
    features: [
      { key: "cover_letters", type: "limit", period: "month", label_en: "Cover letters", label_ar: "خطابات التقديم", value: 40, source: "individual-pro", used: 12, switched_off: false },
      { key: "ats_score", type: "limit", period: "month", label_en: "ATS score check", label_ar: "", value: -1, source: "grant", used: 3, switched_off: false },
      { key: "resume_builder", type: "bool", period: "none", label_en: "Resume builder", label_ar: "", value: true, source: "individual-pro", used: null, switched_off: true },
    ],
  });
});

describe("SubjectTab", () => {
  it("searches, picks a user, and shows plan, values, source and usage", async () => {
    wrap();
    fireEvent.change(screen.getByLabelText("subject search"), { target: { value: "ali" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    fireEvent.click(await screen.findByRole("button", { name: "ali@example.test" }));
    const box = await screen.findByTestId("subject-snapshot");
    expect(m.searchPricingSubjects).toHaveBeenCalledWith("user", "ali");
    expect(m.getSubjectSnapshot).toHaveBeenCalledWith("user", "7");
    expect(box.textContent).toMatch(/individual-pro/);
    expect(box.textContent).toMatch(/limits not enforced/);
    const rows = box.querySelectorAll("tbody tr");
    expect(rows[0].textContent).toMatch(/Cover letters.*40.*individual-pro.*12/);
    expect(rows[1].textContent).toMatch(/unlimited.*grant.*3/);
    expect(rows[2].textContent).toMatch(/yes \(switched off\)/);
  });

  it("does not search for fewer than two characters and switches type to company", async () => {
    wrap();
    expect(screen.getByRole("button", { name: "Search" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("subject type"), { target: { value: "company" } });
    fireEvent.change(screen.getByLabelText("subject search"), { target: { value: "Acme" } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(m.searchPricingSubjects).toHaveBeenCalledWith("company", "Acme"));
  });
});
