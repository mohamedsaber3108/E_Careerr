import { copyFor } from "./copy";

export interface FactsJob {
  salary_display?: string | null;
  salary_min?: number | null;
  salary_max?: number | null;
  salary_currency?: string | null;
  location?: string;
  location_type?: string;
  experience_level?: string;
  posted_ago?: string | null;
}

/** The salary text, or null. Only a published salary is shown; nothing is estimated here. */
export function publishedSalary(job: FactsJob): string | null {
  if (job.salary_display) return job.salary_display;
  if (job.salary_min && job.salary_max) {
    return `${job.salary_min.toLocaleString()}–${job.salary_max.toLocaleString()} ${job.salary_currency ?? ""}`.trim();
  }
  return null;
}

interface Props {
  job: FactsJob;
  isAr: boolean;
  /** "Link verified N hours ago", from verifiedCheckedLabel; null when never verified. */
  verifiedLabel?: string | null;
}

export function JobFactsStrip({ job, isAr, verifiedLabel }: Props) {
  const t = copyFor(isAr);
  const facts: Array<[string, string]> = [
    [t.salary, publishedSalary(job) ?? t.salaryNotPublished],
    [t.location, [job.location, job.location_type].filter(Boolean).join(" · ")],
    [t.level, job.experience_level ?? ""],
    [t.posted, job.posted_ago ?? ""],
  ];
  return (
    <section aria-label={t.factsTitle}>
      <dl className="grid grid-cols-2 sm:grid-cols-4 gap-4">
        {facts.filter(([, v]) => v).map(([k, v]) => (
          <div key={k} className="bg-surface-2 rounded-xl p-4">
            <dt className="text-caption text-muted-foreground">{k}</dt>
            <dd className="text-body font-medium mt-0.5 capitalize">{v}</dd>
          </div>
        ))}
      </dl>
      {verifiedLabel && <p className="mt-2 text-caption text-muted-foreground">{verifiedLabel}</p>}
    </section>
  );
}
