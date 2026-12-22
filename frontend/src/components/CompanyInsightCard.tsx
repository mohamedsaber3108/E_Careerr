import { useEffect, useState } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { fetchCompanyInsight, type CompanyInsight } from "@/services/jobs";
import { formatNumber } from "@/lib/format";
// Named imports: the build ships only this block of each language file.
import { companyInsight as enBlock } from "@/i18n/en.json";
import { companyInsight as arBlock } from "@/i18n/ar.json";

function fill(text: string, values: Record<string, string | number>) {
  return text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(values[k] ?? ""));
}

/**
 * "Company at a glance" on a company page (spec 14 E4). Every number comes from the server: hiring pace, the share of
 * open jobs with a verified employer link, and our users' reply rate (only when the sample is large enough).
 * Renders nothing while loading, on any error and while the company_insight switch is off (403).
 */
export function CompanyInsightCard({ slug, isAr }: { slug: string; isAr: boolean }) {
  const t = isAr ? arBlock : enBlock;
  const lang = isAr ? "ar" : "en";
  const n = (v: number) => formatNumber(v, lang);
  const [data, setData] = useState<CompanyInsight | null>(null);
  useEffect(() => {
    let alive = true;
    fetchCompanyInsight(slug)
      .then((d) => alive && setData(d))
      .catch(() => alive && setData(null));
    return () => {
      alive = false;
    };
  }, [slug]);
  if (!data) return null;
  const { velocity: v, direct_apply: d, response: r } = data;
  const trend =
    v.trend === "up" ? fill(t.trendUp, { before: n(v.posted_before) })
    : v.trend === "down" ? fill(t.trendDown, { before: n(v.posted_before) })
    : v.trend === "same" ? t.trendSame : "";
  return (
    <Card className="mb-8" data-testid="company-insight">
      <CardContent className="p-6 space-y-4">
        <h2 className="text-heading-3">{t.title}</h2>
        <dl className="grid gap-4 md:grid-cols-3">
          <div>
            <dt className="text-caption font-medium text-muted-foreground">{t.velocityTitle}</dt>
            <dd className="mt-1 text-body" data-testid="insight-velocity">
              {v.trend === null ? t.velocityNone : fill(t.velocity, { n: n(v.posted_recent) })}
              {trend && <span className="block text-caption text-muted-foreground">{trend}</span>}
            </dd>
          </div>
          <div>
            <dt className="text-caption font-medium text-muted-foreground">{t.directTitle}</dt>
            <dd className="mt-1 text-body" data-testid="insight-direct">
              {d.share === null ? t.directNone : fill(t.direct, { pct: n(d.share), direct: n(d.direct_jobs), open: n(d.open_jobs) })}
            </dd>
          </div>
          <div>
            <dt className="text-caption font-medium text-muted-foreground">{t.responseTitle}</dt>
            <dd className="mt-1 text-body" data-testid="insight-response">
              {r.rate === null || r.applications === null || r.responses === null
                ? t.responseNotEnough
                : fill(t.response, { pct: n(r.rate), responses: n(r.responses), applications: n(r.applications) })}
            </dd>
          </div>
        </dl>
        <p className="text-caption text-muted-foreground">{t.note}</p>
      </CardContent>
    </Card>
  );
}
