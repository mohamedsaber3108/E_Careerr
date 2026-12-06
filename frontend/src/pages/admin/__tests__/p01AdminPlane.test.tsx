import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listSavedViews: vi.fn(),
  createSavedView: vi.fn(),
  deleteSavedView: vi.fn(),
  fetchAuditEvents: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminSavedViews", () => ({
  listSavedViews: mocks.listSavedViews,
  createSavedView: mocks.createSavedView,
  deleteSavedView: mocks.deleteSavedView,
}));
vi.mock("@/services/audit", () => ({ fetchAuditEvents: mocks.fetchAuditEvents }));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import { SavedViewsBar } from "../modules/SavedViewsBar";
import { RecordHistoryDialog } from "../modules/RecordHistory";
import { num, when, word } from "../modules/common";

const wrap = (ui: React.ReactElement) =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && (m as ReturnType<typeof vi.fn>).mockReset());
  mocks.lang = "en";
});

describe("SavedViewsBar", () => {
  it("saves the current filters to the server through a dialog and applies a saved view", async () => {
    mocks.listSavedViews.mockResolvedValue({ results: [{ uuid: "v1", module: "jobs", name: "Remote", params: { search: "remote" } }] });
    mocks.createSavedView.mockResolvedValue({});
    const onApply = vi.fn();
    wrap(<SavedViewsBar module="jobs" params={{ search: "cairo" }} onApply={onApply} />);
    fireEvent.click(await screen.findByRole("button", { name: /Save view/ }));
    fireEvent.change(await screen.findByLabelText("View name"), { target: { value: "Cairo" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(mocks.createSavedView).toHaveBeenCalledWith("jobs", "Cairo", { search: "cairo" }));
    fireEvent.change(screen.getByLabelText("Saved views"), { target: { value: "v1" } });
    expect(onApply).toHaveBeenCalledWith({ search: "remote" });
  });

  it("renders nothing when the switch is off (list refused)", async () => {
    mocks.listSavedViews.mockRejectedValue(new Error("off"));
    const { container } = wrap(<SavedViewsBar module="jobs" params={{}} onApply={vi.fn()} />);
    await waitFor(() => expect(mocks.listSavedViews).toHaveBeenCalled());
    expect(container.textContent).toBe("");
  });

  it("uses Arabic labels", async () => {
    mocks.lang = "ar";
    mocks.listSavedViews.mockResolvedValue({ results: [] });
    wrap(<SavedViewsBar module="jobs" params={{}} onApply={vi.fn()} />);
    expect(await screen.findByRole("button", { name: /حفظ العرض/ })).toBeInTheDocument();
  });
});

describe("RecordHistoryDialog", () => {
  it("reads the audit log filtered by the record target", async () => {
    mocks.fetchAuditEvents.mockResolvedValue({ count: 0, total_pages: 1, current_page: 1, results: [] });
    render(<RecordHistoryDialog target="company:5" title="Acme" onClose={vi.fn()} />);
    await waitFor(() => expect(mocks.fetchAuditEvents).toHaveBeenCalledWith(expect.objectContaining({ target: "company:5" })));
  });
});

describe("console words and formats", () => {
  it("translates badge words and keeps unknown codes", () => {
    expect(word("critical", true)).toBe("حرج");
    expect(word("critical", false)).toBe("Critical");
    expect(word("email", true)).toBe("البريد الإلكتروني");
    expect(word("mfa", true)).toBe("التحقق الثنائي");
    expect(word("custom_code", true)).toBe("custom_code");
  });

  it("formats numbers and dates with the chosen language, not the browser", () => {
    expect(num(1234, true)).toBe((1234).toLocaleString("ar-EG"));
    expect(num(1234, false)).toBe((1234).toLocaleString("en-GB"));
    expect(when("2026-12-05T10:00:00Z", true)).toBe(new Date("2026-12-05T10:00:00Z").toLocaleString("ar-EG"));
  });
});
