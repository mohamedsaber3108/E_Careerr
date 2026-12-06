import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "@/hooks/use-auth";
import { fetchGroupedJobs } from "@/services/jobs";
import type { GroupedJobs as GroupedJobsData } from "@/services/jobs";
import { copyFor } from "./copy";

/**
 * Spec 06 task 3: three short groups above the classic list. Renders nothing for visitors, while
 * new_job_page is off, without a profile, or when every group is empty. The classic list stays below.
 */
export function GroupedJobs({ isAr }: { isAr: boolean }) {
  const { isAuthenticated } = useAuth();
  const [data, setData] = useState<GroupedJobsData | null>(null);
  const t = copyFor(isAr);

  useEffect(() => {
    if (!isAuthenticated) return;
    let active = true;
    fetchGroupedJobs().then((d) => active && setData(d)).catch(() => {});
    return () => { active = false; };
  }, [isAuthenticated]);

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
              <li key={job.id} className="rounded-xl border p-3">
                <Link to={`/app/jobs/${job.slug}`} className="font-medium text-primary link-underline">{job.title}</Link>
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
