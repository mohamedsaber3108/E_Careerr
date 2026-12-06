import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { fetchGroupedJobs } from "@/services/jobs";
import type { GroupedJobs as GroupedJobsData } from "@/services/jobs";
import { copyFor, listCopyFor } from "./copy";

/**
 * Spec 06 task 3: three short groups above the classic list. Renders nothing for visitors, while
 * new_job_page is off, without a profile, or when every group is empty. The classic list stays below.
 */
export function GroupedJobs({ isAr }: { isAr: boolean }) {
  const { isAuthenticated } = useAuth();
  const [data, setData] = useState<GroupedJobsData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const t = copyFor(isAr);
  const l = listCopyFor(isAr);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    setLoading(true);
    setError(false);
    fetchGroupedJobs()
      .then((d) => { if (active) { setData(d); setLoading(false); } })
      .catch(() => { if (active) { setError(true); setLoading(false); } });
    return () => { active = false; };
  }, [isAuthenticated, reloadKey]);

  if (isAuthenticated && loading) {
    return <p className="mb-6 text-caption text-muted-foreground" role="status">{l.groupsLoading}</p>;
  }
  if (isAuthenticated && error) {
    return (
      <div className="mb-6 flex flex-wrap items-center gap-3 text-caption text-muted-foreground" role="alert">
        <span>{l.groupsError}</span>
        <button type="button" onClick={() => setReloadKey((k) => k + 1)} className="text-primary link-underline">{l.groupsRetry}</button>
      </div>
    );
  }
  if (!data?.enabled || !data.profile_ready) return null;
  const sections = [
    { key: "ready", label: t.groupReady },
    { key: "one_skill_away", label: t.groupOneSkill },
    { key: "next_step", label: t.groupNextStep },
  ] as const;
  const visible = sections.filter((s) => (data.groups[s.key] ?? []).length > 0);
  if (visible.length === 0) return null;

  return (
    <section aria-label={t.groupsTitle} className="mb-6 space-y-5" data-testid="grouped-jobs">
      {visible.map((s) => (
        <div key={s.key}>
          <h2 className="text-heading-3 mb-2">{s.label}</h2>
          <ul className="grid gap-2 sm:grid-cols-2">
            {data.groups[s.key].map((job) => (
              <li key={job.id} className="min-w-0 rounded-xl border p-3">
                <Link to={`/app/jobs/${job.slug}`} className="font-medium text-primary link-underline break-words">{job.title}</Link>
                <p className="text-caption text-muted-foreground">{job.company_name}</p>
                {typeof job.match_score === "number" && (
                  <p className="text-caption">{job.match_score}%</p>
                )}
                {s.key === "one_skill_away" && job.missing_skills && job.missing_skills.length > 0 && (
                  <p className="text-caption text-muted-foreground">{t.groupMissing}: {job.missing_skills.join(", ")}</p>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}
