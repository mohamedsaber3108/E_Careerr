import { describe, it, expect, vi } from "vitest";
import { screen } from "@testing-library/react";
import { renderRtl } from "@/test/rtl";

const mocks = vi.hoisted(() => ({ fetchBoard: vi.fn(), update: vi.fn(), outcomes: vi.fn() }));
vi.mock("@/services/jobs", () => ({ fetchTrackerBoard: mocks.fetchBoard, updateTrackerCard: mocks.update, fetchTrackerOutcomes: mocks.outcomes }));

import { TrackerBoard } from "../TrackerBoard";

const STAGES = ["saved", "opened", "applied", "interview", "offer", "closed"];

describe("TrackerBoard (ar/rtl)", () => {
  it("renders Arabic columns in stage order under dir=rtl, so the browser mirrors them", async () => {
    mocks.outcomes.mockResolvedValue({ min_sample: 5, total: { applied: 0, responses: 0, rate: null }, by_cv: [], by_source: [] });
    mocks.fetchBoard.mockResolvedValue({
      stages: STAGES,
      cards: [{ id: 1, stage: "opened", notes: "", reminder_at: null, stage_changed_at: "2026-12-09T10:00:00Z",
        job: { slug: "a", title: "مهندس", company_name: "شركة" } }],
    });
    renderRtl(<TrackerBoard isAr />);
    await screen.findByText("مهندس");
    expect(document.documentElement.getAttribute("dir")).toBe("rtl");
    const names = screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"));
    expect(names).toEqual(["محفوظة", "فتحت رابط التقديم", "قدّمت (بتأكيدك)", "مقابلة", "عرض", "مرفوضة / مغلقة"]);
    expect(screen.getByRole("button", { name: "قدّمت" })).toBeTruthy();
  });
});
