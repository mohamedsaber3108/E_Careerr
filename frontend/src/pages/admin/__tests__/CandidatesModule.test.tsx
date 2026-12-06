import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const mocks = vi.hoisted(() => ({
  listDropOffs: vi.fn(),
  getCandidate: vi.fn(),
  nudgeCandidate: vi.fn(),
  lang: "en" as "en" | "ar",
}));

vi.mock("@/services/adminCandidates", () => ({
  listDropOffs: mocks.listDropOffs,
  getCandidate: mocks.getCandidate,
  nudgeCandidate: mocks.nudgeCandidate,
}));
vi.mock("@/hooks/use-theme", () => ({
  useTheme: () => ({ lang: mocks.lang, dir: mocks.lang === "ar" ? "rtl" : "ltr" }),
}));

import CandidatesModule from "../modules/CandidatesModule";

const page = (results: unknown[]) => ({
  counts: { no_cv_3d: results.length, no_apply_14d: 0, inactive_30d: 0 },
  flag: "no_cv_3d", total: results.length, page_size: 25, results,
});
const row = { id: 9, email: "sam@x.test", name: "Sam Lee", joined_at: "2026-11-01T10:00:00Z", last_login: null, is_active: true };

const wrap = () =>
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><CandidatesModule /></QueryClientProvider>);

describe("CandidatesModule", () => {
  beforeEach(() => {
    Object.values(mocks).forEach((m) => typeof m === "function" && "mockReset" in m && m.mockReset());
    mocks.lang = "en";
  });

  it("sends a nudge of the kind that matches the open list, with the reason", async () => {
    mocks.listDropOffs.mockResolvedValue(page([row]));
    mocks.nudgeCandidate.mockResolvedValue({ id: 9, kind: "no_cv" });
    wrap();
    expect(await screen.findByText("Sam Lee")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Send nudge" }));
    fireEvent.change(await screen.findByLabelText("Reason"), { target: { value: "support ticket" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(mocks.nudgeCandidate).toHaveBeenCalledWith(9, "no_cv", "support ticket"));
  });

  it("shows unavailable sections as such, not as zero", async () => {
    mocks.listDropOffs.mockResolvedValue(page([row]));
    mocks.getCandidate.mockResolvedValue({
      overview: row, flags: ["no_cv_3d"], profile: null, career: null, cv_versions: null,
      applications: null, alerts: null, interviews: null, talent_score: null, goals: null,
    });
    wrap();
    fireEvent.click(await screen.findByRole("button", { name: "Details" }));
    expect((await screen.findAllByText("Unavailable")).length).toBeGreaterThan(3);
  });

  it("shows the empty state in Arabic", async () => {
    mocks.lang = "ar";
    mocks.listDropOffs.mockResolvedValue(page([]));
    wrap();
    expect(await screen.findByText("لا يوجد مرشحون في هذه القائمة.")).toBeInTheDocument();
  });
});
