/** O19-8.1 S9: source health verdicts and the health table. */
import { describe, it, expect } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { sourceHealth, sortByHealth } from "@/lib/source-health";
import { SourceHealthTable } from "@/components/admin/SourceHealthTable";
import type { Source } from "@/services/jobs";

const NOW = new Date("2026-11-30T12:00:00Z");
const HOURS = (h: number) => new Date(NOW.getTime() - h * 3600 * 1000).toISOString();

let n = 0;
function src(over: Partial<Source>): Source {
  n += 1;
  return {
    id: n, uuid: `u${n}`, name: `Source ${n}`, slug: `s-${n}`, url: "https://x.example.com", logo_url: "",
    type: "ats", is_active: true, lifecycle_state: "active", last_run_at: HOURS(1), last_run_status: "success",
    last_success_at: HOURS(1), jobs_found_last_run: 10, error_count: 0, consecutive_zero_yield_runs: 0,
    ...over,
  } as Source;
}

describe("sourceHealth", () => {
  it.each([
    ["paused wins", { is_active: false, last_run_status: "failed" }, "paused"],
    ["failed run", { last_run_status: "failed" }, "failing"],
    ["degraded state", { lifecycle_state: "degraded" as const }, "failing"],
    ["many errors", { error_count: 3 }, "failing"],
    ["zero yield", { consecutive_zero_yield_runs: 3 }, "zero_yield"],
    ["never run", { last_run_at: null, last_run_status: "never", last_success_at: null }, "never_run"],
    ["old success", { last_success_at: HOURS(49) }, "stale"],
    ["no success yet", { last_success_at: null }, "stale"],
    ["fresh", {}, "ok"],
    ["two errors still ok", { error_count: 2 }, "ok"],
    ["first run in progress", { last_run_status: "running", last_run_at: HOURS(1), last_success_at: null }, "running"],
    ["run stuck for days", { last_run_status: "running", last_run_at: HOURS(72), last_success_at: null }, "stale"],
    ["bad success date", { last_success_at: "not-a-date" }, "stale"],
    ["bad run date, no success", { last_run_at: "x", last_success_at: null }, "never_run"],
    ["disabled lifecycle", { lifecycle_state: "disabled" as const }, "paused"],
    ["migrated lifecycle", { lifecycle_state: "migrated" as const }, "moved"],
  ])("%s", (_name, over, want) => {
    expect(sourceHealth(src(over as Partial<Source>), NOW)).toBe(want);
  });

  it("sorts worst first, paused last", () => {
    const list = [src({ name: "Ok" }), src({ name: "Paused", is_active: false }), src({ name: "Broken", last_run_status: "failed" }), src({ name: "Old", last_success_at: HOURS(100) })];
    expect(sortByHealth(list, NOW).map((r) => r.source.name)).toEqual(["Broken", "Old", "Ok", "Paused"]);
  });
});

describe("SourceHealthTable", () => {
  const list = () => [
    src({ name: "Broken", slug: "broken", last_run_status: "failed", error_count: 5 }),
    src({ name: "Fine", slug: "fine" }),
    src({ name: "Quiet", slug: "quiet", consecutive_zero_yield_runs: 4 }),
  ];

  it("shows only sources that need attention by default, with a real count", () => {
    render(<SourceHealthTable sources={list()} isAr={false} now={NOW} />);
    expect(screen.getByTestId("source-health-summary").textContent).toBe("2 of 3 sources need attention");
    expect(screen.getByTestId("health-row-broken")).toBeInTheDocument();
    expect(screen.getByTestId("health-row-quiet")).toBeInTheDocument();
    expect(screen.queryByTestId("health-row-fine")).toBeNull();
    expect(screen.getByText("Failing")).toBeInTheDocument();
    expect(screen.getByText("No jobs found")).toBeInTheDocument();
  });

  it("unticking shows every source", () => {
    render(<SourceHealthTable sources={list()} isAr={false} now={NOW} />);
    fireEvent.click(screen.getByLabelText("Needs attention only"));
    expect(screen.getByTestId("health-row-fine")).toBeInTheDocument();
  });

  it("all healthy: says so", () => {
    render(<SourceHealthTable sources={[src({ slug: "a" })]} isAr={false} now={NOW} />);
    expect(screen.getByText("No source needs attention.")).toBeInTheDocument();
  });

  it("Arabic labels, count line and RTL", () => {
    const { container } = render(<SourceHealthTable sources={list()} isAr now={NOW} />);
    expect(screen.getByText("صحة المصادر")).toBeInTheDocument();
    expect(screen.getByText("متعطّل")).toBeInTheDocument();
    expect(screen.getByTestId("source-health-summary").textContent).toBe("مصادر تحتاج إلى متابعة: 2 من 3");
    expect(container.querySelector("[dir]")?.getAttribute("dir")).toBe("rtl");
  });
});
