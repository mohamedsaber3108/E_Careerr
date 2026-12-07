import { useQuery } from "@tanstack/react-query";
import { Package } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { apiRequest } from "@/services/client";
import { StateBox, num, useIsAr, word } from "./common";

/**
 * Subscription plans and company subscriptions moved out of the classic admin dashboard (spec 01 task 5, PackagesTab).
 * Read only, same endpoints as before: GET /admin-api/plans/ and /admin-api/subscriptions/. Named "Legacy" because the
 * console module `pricing` edits the new catalogue, a different screen.
 */
interface Plan {
  uuid: string;
  name: string;
  description?: string;
  is_active?: boolean;
  job_posting_limit?: number;
  candidate_search_limit?: number;
  ai_features_enabled?: boolean;
}
interface Sub { uuid: string; company_name: string; plan_name: string; status: string }

const asList = <T,>(d: unknown): T[] => (Array.isArray(d) ? (d as T[]) : ((d as { results?: T[] } | null)?.results ?? []));

export default function LegacyPackagesModule() {
  const isAr = useIsAr();
  const plans = useQuery({ queryKey: ["admin", "legacy-plans"], queryFn: async () => asList<Plan>(await apiRequest("/admin-api/plans/")) });
  const subs = useQuery({ queryKey: ["admin", "legacy-subscriptions"], queryFn: async () => asList<Sub>(await apiRequest("/admin-api/subscriptions/")) });
  const unlimited = "∞";

  return (
    <section aria-labelledby="pk-h" className="space-y-4">
      <div className="flex items-center gap-3">
        <Package className="h-5 w-5 text-primary" aria-hidden="true" />
        <h2 id="pk-h" className="text-lg font-semibold">{isAr ? "الباقات والاشتراكات (العرض القديم)" : "Plans and subscriptions (classic)"}</h2>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="space-y-2">
          <h3 className="font-medium">{isAr ? "خطط الاشتراك" : "Subscription plans"} ({num(plans.data?.length ?? 0, isAr)})</h3>
          <StateBox loading={plans.isLoading} error={plans.error} empty={(plans.data?.length ?? 0) === 0}
            emptyText={isAr ? "لا توجد خطط بعد." : "No plans created yet."}>
            {plans.data?.map((p) => (
              <Card key={p.uuid}><CardContent className="space-y-2 p-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-medium">{p.name}</p>
                    <p className="text-xs text-muted-foreground">{p.description || (isAr ? "بلا وصف" : "No description")}</p>
                  </div>
                  <Badge variant={p.is_active ? "default" : "secondary"}>{p.is_active ? (isAr ? "نشطة" : "Active") : (isAr ? "غير نشطة" : "Inactive")}</Badge>
                </div>
                <div className="flex gap-3 text-xs text-muted-foreground">
                  <span>{isAr ? "الوظائف" : "Jobs"}: {p.job_posting_limit ? num(p.job_posting_limit, isAr) : unlimited}</span>
                  <span>{isAr ? "البحث" : "Search"}: {p.candidate_search_limit ? num(p.candidate_search_limit, isAr) : unlimited}</span>
                  <span>{isAr ? "الذكاء الاصطناعي" : "AI"}: {p.ai_features_enabled ? (isAr ? "نعم" : "Yes") : (isAr ? "لا" : "No")}</span>
                </div>
              </CardContent></Card>
            ))}
          </StateBox>
        </div>
        <div className="space-y-2">
          <h3 className="font-medium">{isAr ? "اشتراكات الشركات" : "Company subscriptions"} ({num(subs.data?.length ?? 0, isAr)})</h3>
          <StateBox loading={subs.isLoading} error={subs.error} empty={(subs.data?.length ?? 0) === 0}
            emptyText={isAr ? "لا توجد اشتراكات بعد." : "No subscriptions yet."}>
            {subs.data?.map((s) => (
              <Card key={s.uuid}><CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <div>
                    <p className="font-medium">{s.company_name}</p>
                    <p className="text-xs text-muted-foreground">{isAr ? "الخطة" : "Plan"}: {s.plan_name}</p>
                  </div>
                  <Badge variant={s.status === "active" ? "default" : "secondary"}>{word(s.status, isAr)}</Badge>
                </div>
              </CardContent></Card>
            ))}
          </StateBox>
        </div>
      </div>
    </section>
  );
}
