import { useQuery } from "@tanstack/react-query";
import { getCompanyOverview } from "@/services/adminCompanies";
import { StateBox, useIsAr } from "./common";

/** Read-only company panel: team, jobs, applicants by stage, usage, listing quality, response time, funnel. */
export default function CompanyInsights({ uuid }: { uuid: string }) {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "company-overview", uuid], queryFn: () => getCompanyOverview(uuid), retry: false });
  const d = q.data;
  const none = "—";
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={!d} emptyText={isAr ? "لا توجد بيانات." : "No data."}>
      {d && (
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="font-medium">{isAr ? "الفريق" : "Team"}</dt>
            <dd>{d.team.employers.length + d.team.members.length} · {isAr ? "مقاعد نشطة" : "active seats"} {d.team.active_seats}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "الوظائف" : "Jobs"}</dt>
            <dd>
              {Object.entries(d.jobs.by_status).map(([k, v]) => `${k}: ${v}`).join(" · ") || none}
              {d.jobs.expired > 0 ? ` · ${isAr ? "منتهية" : "expired"}: ${d.jobs.expired}` : ""}
            </dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "المتقدمون حسب المرحلة" : "Applicants by stage"}</dt>
            <dd>{Object.entries(d.applicants.by_stage).map(([k, v]) => `${k}: ${v}`).join(" · ") || none}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "قمع التوظيف" : "Hiring funnel"}</dt>
            <dd>{d.funnel.applied} → {d.funnel.viewed} → {d.funnel.shortlisted} ({isAr ? "مرفوض" : "rejected"} {d.funnel.rejected})</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "جودة الإعلانات" : "Listing quality"}</dt>
            <dd>{d.quality.average === null ? none : `${d.quality.average}/100`}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "زمن الاستجابة (وسيط)" : "Response time (median)"}</dt>
            <dd>
              {d.response_time.median_hours === null ? none : `${d.response_time.median_hours} ${isAr ? "ساعة" : "h"}`}
              {` (${d.response_time.responded}/${d.response_time.total})`}
            </dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "الخطة" : "Plan"}</dt>
            <dd>
              {d.usage.plan ? `${d.usage.plan.name} (${d.usage.plan.status})` : (isAr ? "بلا خطة" : "No plan")}
              {` · ${isAr ? "وظائف نشطة" : "active jobs"} ${d.usage.active_postings}`}
              {d.usage.plan && d.usage.plan.job_posting_limit > 0 ? `/${d.usage.plan.job_posting_limit}` : ""}
            </dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "الاستخدام" : "Usage"}</dt>
            <dd>{isAr ? "مشاهدات" : "views"} {d.usage.views} · {isAr ? "نقرات" : "clicks"} {d.usage.clicks} · {isAr ? "تقديمات 30 يومًا" : "applications 30d"} {d.usage.applications_30d}</dd>
          </div>
        </dl>
      )}
    </StateBox>
  );
}
