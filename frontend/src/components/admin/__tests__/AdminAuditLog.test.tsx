/**
 * O19-11.3: the admin audit screen reads GET /admin-api/audit/ with filters,
 * shows rows, pages, and gives clear messages for 403 and bad dates (EN, AR).
 */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor, within } from "@testing-library/react";
import { AdminAuditLog } from "../AdminAuditLog";
import { ApiError } from "@/services/client";

const mocks = vi.hoisted(() => ({
  fetchAuditEvents: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/audit", () => ({ fetchAuditEvents: mocks.fetchAuditEvents }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

const row = (id: number, over: Record<string, unknown> = {}) => ({
  id,
  created_at: "2026-11-30T10:00:00Z",
  actor_email: "admin@example.com",
  action: "POST /api/v1/admin-api/feature-flags/",
  target: "",
  method: "POST",
  path: "/api/v1/admin-api/feature-flags/",
  status_code: 201,
  result: "allowed",
  ip: "10.0.0.1",
  reason: "",
  ...over,
});

const pageOf = (results: unknown[], current = 1, total = 1, count = results.length) => ({
  count, total_pages: total, current_page: current, results,
});

describe("AdminAuditLog (O19-11.3)", () => {
  beforeEach(() => {
    mocks.fetchAuditEvents.mockReset();
    mocks.lang = "en";
  });

  it("loads page 1 with no filters and shows the rows", async () => {
    mocks.fetchAuditEvents.mockResolvedValue(
      pageOf([row(1), row(2, { result: "denied", status_code: 403, actor_email: "", action: "denied GET /<admin>/" })])
    );
    render(<AdminAuditLog />);
    expect(await screen.findByText("POST /api/v1/admin-api/feature-flags/")).toBeInTheDocument();
    expect(mocks.fetchAuditEvents).toHaveBeenCalledWith({ actor: "", action: "", result: "", from: "", to: "", page: 1 });
    expect(screen.getByText("denied GET /<admin>/")).toBeInTheDocument();
    expect(screen.getByText("system")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("Denied")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 1 (2 events)")).toBeInTheDocument();
  });

  it("sends the filters and resets to page 1", async () => {
    mocks.fetchAuditEvents.mockResolvedValue(pageOf([row(1)]));
    render(<AdminAuditLog />);
    await screen.findByText("POST /api/v1/admin-api/feature-flags/");
    fireEvent.change(screen.getByLabelText("Actor email"), { target: { value: "boss@" } });
    fireEvent.change(screen.getByLabelText("Result"), { target: { value: "denied" } });
    fireEvent.change(screen.getByLabelText("From"), { target: { value: "2026-11-01" } });
    fireEvent.change(screen.getByLabelText("To"), { target: { value: "2026-11-30" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
    await waitFor(() =>
      expect(mocks.fetchAuditEvents).toHaveBeenLastCalledWith({
        actor: "boss@", action: "", result: "denied", from: "2026-11-01", to: "2026-11-30", page: 1,
      })
    );
  });

  it("pages forward and back", async () => {
    mocks.fetchAuditEvents.mockImplementation(({ page }: { page: number }) =>
      Promise.resolve(pageOf([row(page)], page, 2, 51))
    );
    render(<AdminAuditLog />);
    expect(await screen.findByText("Page 1 of 2 (51 events)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Page 2 of 2 (51 events)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  });

  it("403 says the permission is missing, with no rows", async () => {
    mocks.fetchAuditEvents.mockRejectedValue(new ApiError("Forbidden", 403));
    render(<AdminAuditLog />);
    expect((await screen.findByRole("alert")).textContent).toContain("audit.view");
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("400 explains the date rule", async () => {
    mocks.fetchAuditEvents.mockRejectedValue(new ApiError("Bad", 400));
    render(<AdminAuditLog />);
    expect((await screen.findByRole("alert")).textContent).toContain("YYYY-MM-DD");
  });

  it("other errors offer Retry", async () => {
    mocks.fetchAuditEvents.mockRejectedValueOnce(new Error("network")).mockResolvedValue(pageOf([]));
    render(<AdminAuditLog />);
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("No audit events match these filters.")).toBeInTheDocument();
  });

  it("Arabic: labels and messages are in Arabic, layout is RTL", async () => {
    mocks.lang = "ar";
    mocks.fetchAuditEvents.mockRejectedValue(new ApiError("Forbidden", 403));
    const { container } = render(<AdminAuditLog />);
    expect((await screen.findByRole("alert")).textContent).toContain("ليست لديك صلاحية");
    expect(screen.getByRole("heading", { name: "سجل التدقيق" })).toBeInTheDocument();
    expect(container.querySelector("section")?.getAttribute("dir")).toBe("rtl");
  });
});

describe("AdminAuditLog CSV export", () => {
  it("exports with the current filters and the record target, then downloads the file", async () => {
    const exportAuditCsv = vi.fn().mockResolvedValue({ blob: new Blob(["id\n"]), filename: "audit-log.csv", contentType: "text/csv" });
    const downloadBlob = vi.fn();
    vi.resetModules();
    vi.doMock("@/services/audit", () => ({ fetchAuditEvents: vi.fn().mockResolvedValue({ count: 0, total_pages: 1, current_page: 1, results: [] }), exportAuditCsv }));
    vi.doMock("@/services/client", async (orig) => ({ ...(await orig<typeof import("@/services/client")>()), downloadBlob }));
    vi.doMock("@/hooks/use-theme", () => ({ useTheme: () => ({ lang: "en", dir: "ltr" }) }));
    const { AdminAuditLog: Fresh } = await import("../AdminAuditLog");
    render(<Fresh target="company:5" />);
    fireEvent.click(await screen.findByRole("button", { name: "Export CSV" }));
    await waitFor(() => expect(exportAuditCsv).toHaveBeenCalledWith(expect.objectContaining({ target: "company:5" })));
    await waitFor(() => expect(downloadBlob).toHaveBeenCalledWith(expect.any(Blob), "audit-log.csv"));
    expect(screen.getByText(/Up to 5,000 newest rows/)).toBeInTheDocument();
  });
});
