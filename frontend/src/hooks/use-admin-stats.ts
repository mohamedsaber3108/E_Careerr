import { useState, useCallback, useEffect } from "react";
import {
  fetchAdminStats,
  fetchAdminCharts,
  type AdminStats,
  type AdminCharts,
} from "@/services/admin";

export { fetchActivityLogs } from "@/services/admin";

/**
 * Admin overview numbers. CAR-ADM-01: a failed query must never show 0.
 * On error `stats` stays null and `error` is set, so the page shows "—" and
 * an error line with Retry instead of zeros.
 */
export function useAdminStats() {
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [charts, setCharts] = useState<AdminCharts | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [s, c] = await Promise.all([fetchAdminStats(), fetchAdminCharts()]);
      setStats(s);
      setCharts(c);
    } catch (e) {
      setStats(null);
      setCharts(null);
      setError(e instanceof Error && e.message ? e.message : "Could not load the numbers.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  return {
    stats,
    charts: charts ?? { jobs_by_industry: [], jobs_by_source: [] },
    isLoading,
    error,
    reload: load,
  };
}
