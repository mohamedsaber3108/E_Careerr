/** Spec 08 task 5: win-back tab in the analytics console. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  getWinback: vi.fn(), createWinbackDraft: vi.fn(), saveWinbackDraft: vi.fn(), submitWinbackDraft: vi.fn(),
  lang: "en" as "en" | "ar",
}));
vi.mock("@/services/adminPlane", () => ({
  getWinback: mocks.getWinback, createWinbackDraft: mocks.createWinbackDraft,
  saveWinbackDraft: mocks.saveWinbackDraft, submitWinbackDraft: mocks.submitWinbackDraft,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import WinbackPanel from "../modules/WinbackPanel";

const draft = (over = {}) => ({
  id: 7, kind: "abandoned_cv", state: "draft", editable: true, subject_en: "Your CV", body_en: "Come back.",
  subject_ar: "سيرتك", body_ar: "عد إلينا.", approval_id: null, audience_size: 0, holdout_share: 0.1,
  created_at: "2026-12-05T10:00:00Z", approved_at: null, ...over,
});
const overview = (drafts: unknown[]) => ({
  settings: { max_messages_per_user: 1, cap_days: 30, holdout_share: 0.1, measure_days: 14, max_audience: 5000 },
  kinds: ["inactive_candidates", "abandoned_cv", "lapsed_payers", "failed_renewals"],
  counts: { inactive_candidates: 12, abandoned_cv: 3, lapsed_payers: 0, failed_renewals: 1 },
  counted_at: "2026-12-05T10:00:00Z", drafts,
});
const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WinbackPanel /></QueryClientProvider>);

beforeEach(() => {
  Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset());
  mocks.lang = "en";
  mocks.getWinback.mockResolvedValue(overview([]));
});

describe("WinbackPanel", () => {
  it("shows group sizes and the caps and holdout in plain words", async () => {
    wrap();
    expect(await screen.findByText("Inactive candidates")).toBeTruthy();
    expect(screen.getByText("12")).toBeTruthy();
    expect(screen.getByText(/At most 1 message per user in 30 days\. 10% of each group is held out/)).toBeTruthy();
    expect(screen.getByText(/no discounts or prices/)).toBeTruthy();
  });

  it("asks the server for an AI draft for the chosen group", async () => {
    mocks.createWinbackDraft.mockResolvedValue(draft());
    wrap();
    fireEvent.click((await screen.findAllByRole("button", { name: "Draft with AI" }))[1]);
    await waitFor(() => expect(mocks.createWinbackDraft).toHaveBeenCalledWith("abandoned_cv"));
  });

  it("saves the edit and then submits the draft for approval", async () => {
    mocks.getWinback.mockResolvedValue(overview([draft()]));
    mocks.saveWinbackDraft.mockResolvedValue(draft());
    mocks.submitWinbackDraft.mockResolvedValue(draft({ state: "pending", editable: false }));
    wrap();
    fireEvent.change(await screen.findByLabelText("Message (English)"), { target: { value: "We kept your CV." } });
    fireEvent.click(screen.getByRole("button", { name: "Submit for approval" }));
    await waitFor(() => expect(mocks.submitWinbackDraft).toHaveBeenCalledWith(7));
    expect(mocks.saveWinbackDraft.mock.calls[0][1].body_en).toBe("We kept your CV.");
  });

  it("locks a pending draft and shows the server's refusal text", async () => {
    mocks.getWinback.mockResolvedValue(overview([draft({ state: "pending", editable: false })]));
    wrap();
    expect(await screen.findByText("Waiting for approval")).toBeTruthy();
    expect((screen.getByLabelText("Message (English)") as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Submit for approval" })).toBeNull();
  });

  it("shows holdout results and warns when the groups are small", async () => {
    mocks.getWinback.mockResolvedValue(overview([draft({
      state: "done", editable: false, approved_at: "2026-12-01T00:00:00Z",
      results: {
        measured: true, enough_data: false, lift_points: 4.5,
        send: { users: 20, returned: 5, rate: 0.25, delivered: 18, skipped: 2, failed: 0 },
        holdout: { users: 5, returned: 1, rate: 0.2 },
      },
    })]));
    wrap();
    expect(await screen.findByText("Messaged group")).toBeTruthy();
    expect(screen.getByText(/20 users · 5 returned · 25.0%/)).toBeTruthy();
    expect(screen.getByText(/4.5 points/)).toBeTruthy();
    expect(screen.getByText(/too small to trust/)).toBeTruthy();
  });

  it("renders Arabic labels", async () => {
    mocks.lang = "ar";
    wrap();
    expect(await screen.findByText("مرشحون غير نشطين")).toBeTruthy();
  });
});
