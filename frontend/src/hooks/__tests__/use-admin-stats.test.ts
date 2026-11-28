/** CAR-ADM-01: the hook itself returns null stats and an error, never zeros. */
import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, waitFor, act } from "@testing-library/react";
import { useAdminStats } from "../use-admin-stats";

const mocks = vi.hoisted(() => ({ fetchAdminStats: vi.fn(), fetchAdminCharts: vi.fn() }));

vi.mock("@/services/admin", () => ({
  fetchAdminStats: mocks.fetchAdminStats,
  fetchAdminCharts: mocks.fetchAdminCharts,
  fetchActivityLogs: vi.fn(),
}));

describe("useAdminStats (CAR-ADM-01)", () => {
  beforeEach(() => {
    mocks.fetchAdminStats.mockReset();
    mocks.fetchAdminCharts.mockReset();
  });

  it("on failure: stats null, error set, no zero defaults", async () => {
    mocks.fetchAdminStats.mockRejectedValue(new Error("500 Server Error"));
    mocks.fetchAdminCharts.mockResolvedValue({ jobs_by_industry: [], jobs_by_source: [] });
    const { result } = renderHook(() => useAdminStats());
    await waitFor(() => expect(result.current.isLoading).toBe(false));
    expect(result.current.stats).toBeNull();
    expect(result.current.error).toBe("500 Server Error");
  });

  it("on success: real stats, no error; reload clears an old error", async () => {
    mocks.fetchAdminStats.mockRejectedValueOnce(new Error("x"));
    mocks.fetchAdminCharts.mockResolvedValue({ jobs_by_industry: [], jobs_by_source: [] });
    const { result } = renderHook(() => useAdminStats());
    await waitFor(() => expect(result.current.error).toBe("x"));
    mocks.fetchAdminStats.mockResolvedValue({ total_jobs: 3 });
    await act(async () => { await result.current.reload(); });
    expect(result.current.error).toBeNull();
    expect(result.current.stats).toEqual({ total_jobs: 3 });
  });
});
