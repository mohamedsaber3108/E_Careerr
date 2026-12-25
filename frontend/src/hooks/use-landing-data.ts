import { useQuery } from "@tanstack/react-query";
import { fetchJobs, fetchPublicStats } from "@/services/jobs";
import type { Job, Company } from "@/services/jobs";

export interface LandingData {
  featuredJobs: Job[];
  totalJobs: number | null;
  companiesCount: number | null;
  sourcesCount: number | null;
  topCompany: { company: Company; count: number } | null;
}

async function loadLandingData(): Promise<LandingData> {
  // A failed stats call shows "not available", never a guessed number.
  const [jobsRes, stats] = await Promise.all([
    fetchJobs({ page_size: 8 }),
    fetchPublicStats().catch(() => null),
  ]);
  return {
    featuredJobs: jobsRes.results ?? [],
    totalJobs: stats?.open_jobs ?? jobsRes.count ?? null,
    companiesCount: stats?.companies ?? null,
    sourcesCount: stats?.sources ?? null,
    topCompany: stats?.top_company
      ? { company: stats.top_company.company, count: stats.top_company.open_jobs }
      : null,
  };
}

export function useLandingData() {
  return useQuery({
    queryKey: ["landing-data"],
    queryFn: loadLandingData,
    staleTime: 5 * 60 * 1000,
  });
}
