import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { useTheme } from "@/hooks/use-theme";
import { getMyEntitlements, type EntitlementRow } from "@/services/catalogue";
import { valueText } from "./featureText";

function Row({ f }: { f: EntitlementRow }) {
  const { t } = useTranslation();
  const { lang } = useTheme();
  const label = lang === "ar" && f.label_ar ? f.label_ar : f.label_en;
  const capped = f.type === "limit" && typeof f.value === "number" && f.value > 0;
  const used = f.used ?? 0;
  const pct = capped ? Math.min(100, Math.round((used / (f.value as number)) * 100)) : 0;
  return (
    <li className="surface-card p-3" data-testid={`usage-${f.key}`}>
      <div className="flex items-center justify-between gap-2">
        <span className="text-body">{label}</span>
        <span className="text-body font-medium">
          {capped && f.used !== null
            ? t("pricingCatalogue.usageOf", { used, limit: f.value as number })
            : valueText(t, f.type, f.period, f.value)}
        </span>
      </div>
      {capped && f.used !== null && (
        <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-muted" role="progressbar"
          aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
          <div className={`h-full rounded-full ${pct >= 80 ? "bg-warning" : "bg-primary"}`} style={{ width: `${pct}%` }} />
        </div>
      )}
    </li>
  );
}

/**
 * The signed-in user's (or company's) plan, limits and usage this period, from the entitlement engine.
 * `subject` picks the company snapshot on the employer page and the personal one elsewhere.
 */
export function PlanUsagePanel({ subject }: { subject: "user" | "company" }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["entitlements", "me"], queryFn: getMyEntitlements, retry: false });
  if (q.isLoading) {
    return <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>;
  }
  const snap = q.data?.find((s) => s.subject.type === subject);
  if (q.isError || !snap) return null;
  const rows = snap.features.filter((f) => f.value !== false && f.value !== 0 && f.value !== null && !f.switched_off);
  return (
    <section aria-labelledby="usage-h" className="mb-8">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 id="usage-h" className="section-heading mb-0">{t("pricingCatalogue.yourUsage")}</h2>
        {snap.plan && <Badge variant="secondary">{snap.plan}</Badge>}
      </div>
      {!snap.enforced && (
        <p className="mb-3 text-caption text-muted-foreground" role="note">{t("pricingCatalogue.notEnforced")}</p>
      )}
      {rows.length === 0 ? (
        <p className="text-body text-muted-foreground">{t("pricingCatalogue.noPlanData")}</p>
      ) : (
        <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">{rows.map((f) => <Row key={f.key} f={f} />)}</ul>
      )}
      <p className="mt-3 text-caption">
        <Link to="/pricing" className="text-primary link-underline">{t("pricingCatalogue.comparePlans")}</Link>
      </p>
    </section>
  );
}
