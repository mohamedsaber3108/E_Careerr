/** Spec 08 task 4: dashboards, dictionary, segment preview and report builder in the console. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getDashboard: vi.fn(), getDictionary: vi.fn(), listSegments: vi.fn(), previewSegment: vi.fn(),
  saveSegment: vi.fn(), deleteSegment: vi.fn(), listReports: vi.fn(), saveReport: vi.fn(),
  deleteReport: vi.fn(), sendReport: vi.fn(), previewReport: vi.fn(), lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminPlane", () => ({
  getDashboard: mocks.getDashboard, getDictionary: mocks.getDictionary, listSegments: mocks.listSegments,
  previewSegment: mocks.previewSegment, saveSegment: mocks.saveSegment, deleteSegment: mocks.deleteSegment,
  listReports: mocks.listReports, saveReport: mocks.saveReport, deleteReport: mocks.deleteReport,
  sendReport: mocks.sendReport, previewReport: mocks.previewReport,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import AnalyticsModule from "../modules/AnalyticsModule";
import { ruleValue } from "../modules/SegmentsPanel";

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AnalyticsModule /></QueryClientProvider>);

const dict = {
  metrics: [{ key: "signups", dashboard: "candidate", label_en: "New candidates", label_ar: "مرشحون جدد",
    definition_en: "Accounts created.", definition_ar: "حسابات منشأة.", source: "accounts_user" }],
};

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset());
  mocks.lang = "en";
  mocks.getDictionary.mockResolvedValue(dict);
  mocks.getDashboard.mockResolvedValue({
    dashboard: "candidate", days: 30, generated_at: "2026-12-05T10:00:00Z", metrics: { signups: 12 }, top_events: [],
  });
  mocks.listSegments.mockResolvedValue({
    segments: [],
    fields: [{ field: "role", ops: ["is"], label: "Role" }, { field: "last_login", ops: ["within", "older"], label: "Last sign-in" }],
  });
  mocks.listReports.mockResolvedValue({ reports: [] });
});

describe("AnalyticsModule", () => {
  it("shows a metric with its dictionary label and the freshness time", async () => {
    wrap();
    expect(await screen.findByText("New candidates")).toBeTruthy();
    expect(screen.getByText("12")).toBeTruthy();
    expect(screen.getByText(/Updated/)).toBeTruthy();
  });

  it("shows Arabic labels in Arabic", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("مرشحون جدد")).toBeTruthy();
  });

  it("lists definitions in the data dictionary tab", async () => {
    wrap();
    fireEvent.click(screen.getByRole("tab", { name: "Data dictionary" }));
    expect(await screen.findByText("Accounts created.")).toBeTruthy();
  });

  it("previews a segment count before saving", async () => {
    mocks.previewSegment.mockResolvedValue({ count: 42, counted_at: "2026-12-05T10:00:00Z" });
    wrap();
    fireEvent.click(screen.getByRole("tab", { name: "Segments" }));
    await waitFor(() => expect(mocks.listSegments).toHaveBeenCalled());
    fireEvent.click(await screen.findAllByRole("button", { name: "Add rule" }).then((b) => b[0]));
    fireEvent.click(screen.getByRole("button", { name: "Preview count" }));
    expect(await screen.findByText(/42 users/)).toBeTruthy();
    expect(mocks.previewSegment.mock.calls[0][0].rules).toHaveLength(1);
  });

  it("converts rule text into API values", () => {
    expect(ruleValue("has_plan", "true")).toBe(true);
    expect(ruleValue("last_login", "30")).toBe(30);
    expect(ruleValue("event", "job_viewed:7:2")).toEqual({ name: "job_viewed", days: 7, min: 2 });
    expect(ruleValue("role", "jobseeker")).toBe("jobseeker");
  });

  it("saves a report with the picked dashboards", async () => {
    mocks.saveReport.mockResolvedValue({});
    wrap();
    fireEvent.click(screen.getByRole("tab", { name: "Reports" }));
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Weekly" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.saveReport).toHaveBeenCalled());
    expect(mocks.saveReport.mock.calls[0][0]).toMatchObject({ name: "Weekly", dashboards: ["candidate"], days: 30 });
  });
});
