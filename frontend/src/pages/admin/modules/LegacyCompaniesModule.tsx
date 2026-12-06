import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { apiRequest } from "@/services/client";
import { StateBox, num, useIsAr, when, word } from "./common";

/**
 * Companies directory moved out of the classic admin dashboard (spec 01 task 5, CompaniesTab).
 * Same endpoints as before: GET /admin-api/companies/ and /admin-api/companies/<uuid>/. Named "Legacy" because the
 * console module `companies` is the verification queue, a different screen.
 */
interface CompanyRow {
  uuid: string;
  name: string;
  industry?: string;
  size?: string;
  job_count?: number;
  status?: string;
  created_at?: string;
}

export default function LegacyCompaniesModule() {
  const isAr = useIsAr();
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["admin", "companies-directory"],
    queryFn: () => apiRequest<{ results?: CompanyRow[] }>("/admin-api/companies/"),
  });
  const detail = useQuery({
    queryKey: ["admin", "companies-directory", open],
    enabled: open !== null,
    queryFn: () => apiRequest<Record<string, unknown>>(`/admin-api/companies/${open}/`),
  });
  const rows = list.data?.results ?? [];
  const d = detail.data;

  return (
    <section aria-labelledby="cd-h" className="space-y-4">
      <div className="flex items-center gap-3">
        <Building2 className="h-5 w-5 text-primary" aria-hidden="true" />
        <h2 id="cd-h" className="text-lg font-semibold">{isAr ? "دليل الشركات" : "Company directory"}</h2>
        <Badge variant="secondary">{num(rows.length, isAr)} {isAr ? "شركة" : "companies"}</Badge>
      </div>
      <StateBox loading={list.isLoading} error={list.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد شركات مسجلة بعد." : "No companies registered yet."}>
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b">
                  <th className="p-3 text-start font-medium">{isAr ? "الاسم" : "Name"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "المجال" : "Industry"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "الحجم" : "Size"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "الوظائف" : "Jobs"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "الحالة" : "Status"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "تاريخ الإنشاء" : "Created"}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.uuid} className="cursor-pointer border-b last:border-0 hover:bg-muted/50"
                    tabIndex={0} onClick={() => setOpen(c.uuid)} onKeyDown={(e) => { if (e.key === "Enter") setOpen(c.uuid); }}>
                    <td className="p-3 font-medium">{c.name}</td>
                    <td className="p-3 text-muted-foreground">{c.industry || "—"}</td>
                    <td className="p-3 text-muted-foreground">{c.size || "—"}</td>
                    <td className="p-3"><Badge variant="secondary">{num(c.job_count ?? 0, isAr)}</Badge></td>
                    <td className="p-3"><Badge variant={c.status === "active" ? "default" : "outline"}>{word(c.status || "unknown", isAr)}</Badge></td>
                    <td className="p-3 whitespace-nowrap text-muted-foreground">{when(c.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </StateBox>
      {open !== null && (
        <StateBox loading={detail.isLoading} error={detail.error}>
          {d && (
            <Card><CardContent className="space-y-3 p-5">
              <div className="flex items-center justify-between">
                <h3 className="font-medium">{String(d.name ?? "")}</h3>
                <Button variant="ghost" size="sm" onClick={() => setOpen(null)}>{isAr ? "إغلاق" : "Close"}</Button>
              </div>
              <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
                {Object.entries(d).filter(([k]) => !["uuid", "id"].includes(k)).map(([key, value]) => (
                  <div key={key}>
                    <dt className="text-[10px] capitalize text-muted-foreground">{key.replace(/_/g, " ")}</dt>
                    <dd className="mt-0.5 text-xs"><bdi>{typeof value === "object" ? JSON.stringify(value) : String(value ?? "—")}</bdi></dd>
                  </div>
                ))}
              </dl>
            </CardContent></Card>
          )}
        </StateBox>
      )}
    </section>
  );
}
