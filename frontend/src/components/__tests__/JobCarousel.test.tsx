/** FE-11: the job carousel follows RTL (direction, arrow keys, live switch) and speaks Arabic. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";

const m = vi.hoisted(() => {
  const api = {
    scrollPrev: vi.fn(),
    scrollNext: vi.fn(),
    canScrollPrev: vi.fn(() => true),
    canScrollNext: vi.fn(() => true),
    on: vi.fn(),
    off: vi.fn(),
  };
  return { api, opts: [] as Array<Record<string, unknown>> };
});

vi.mock("embla-carousel-react", () => ({
  default: (opts: Record<string, unknown>) => {
    m.opts.push(opts);
    return [vi.fn(), m.api];
  },
}));
vi.mock("@/components/JobCard", () => ({
  JobCard: ({ job }: { job: { title: string } }) => <div data-testid="card">{job.title}</div>,
}));

import { JobCarousel } from "../JobCarousel";
import type { Job } from "@/services/jobs";

const jobs = [
  { id: 1, title: "Backend Engineer" },
  { id: 2, title: "Data Analyst" },
  { id: 3, title: "Designer" },
] as unknown as Job[];

const renderIt = (isAr = false, list = jobs) =>
  render(<JobCarousel jobs={list} title={isAr ? "وظائف مشابهة" : "Similar jobs"} isAr={isAr} isSaved={() => false} onToggleSave={() => {}} />);

describe("JobCarousel", () => {
  beforeEach(() => {
    m.opts.length = 0;
    m.api.scrollPrev.mockClear();
    m.api.scrollNext.mockClear();
    document.documentElement.dir = "ltr";
  });
  afterEach(() => {
    document.documentElement.dir = "ltr";
  });

  it("renders every job as a labelled slide inside a named region", () => {
    renderIt();
    expect(screen.getByRole("region", { name: "Similar jobs" })).toBeInTheDocument();
    expect(screen.getAllByTestId("card")).toHaveLength(3);
    expect(screen.getByRole("group", { name: "2 of 3" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next job" })).toBeInTheDocument();
  });

  it("uses Arabic labels and RTL direction in Arabic", () => {
    document.documentElement.dir = "rtl";
    renderIt(true);
    expect(screen.getByRole("button", { name: "الوظيفة التالية" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "الوظيفة السابقة" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "1 من 3" })).toBeInTheDocument();
    expect(m.opts.at(-1)?.direction).toBe("rtl");
  });

  it("swaps arrow keys in RTL so the left arrow moves forward", () => {
    document.documentElement.dir = "rtl";
    renderIt(true);
    fireEvent.keyDown(screen.getByRole("region"), { key: "ArrowLeft" });
    expect(m.api.scrollNext).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(screen.getByRole("region"), { key: "ArrowRight" });
    expect(m.api.scrollPrev).toHaveBeenCalledTimes(1);
  });

  it("keeps arrow keys plain in LTR", () => {
    renderIt();
    fireEvent.keyDown(screen.getByRole("region"), { key: "ArrowRight" });
    expect(m.api.scrollNext).toHaveBeenCalledTimes(1);
  });

  it("follows a language switch while on screen", async () => {
    renderIt();
    expect(m.opts.at(-1)?.direction).toBe("ltr");
    await act(async () => {
      document.documentElement.dir = "rtl";
      await Promise.resolve();
    });
    expect(m.opts.at(-1)?.direction).toBe("rtl");
  });

  it("shows no buttons for a single job and nothing for none", () => {
    const { container, rerender } = renderIt(false, jobs.slice(0, 1));
    expect(screen.queryByRole("button")).toBeNull();
    rerender(<JobCarousel jobs={[]} title="Similar jobs" isAr={false} isSaved={() => false} onToggleSave={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});
