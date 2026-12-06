import { useState, useEffect } from "react";
import { Loader2, Mic } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { apiRequest } from "@/services/client";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";
import { useIsAr } from "./common";

export default function InterviewsTab() {
  const [stats, setStats] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const isAr = useIsAr();

  useEffect(() => {
    apiRequest<any>("/admin-api/interviews/stats/")
      .then(setStats)
      .catch(() => null)
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Mic className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "إدارة المقابلات" : "Interview Management"}</h2>
      </div>

      {stats && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          {[
            { label: isAr ? "إجمالي الجلسات" : "Total Sessions", value: stats.total_sessions },
            { label: isAr ? "المكتملة" : "Completed", value: stats.completed_sessions },
            { label: isAr ? "متوسط الدرجة" : "Avg Score", value: stats.avg_score != null ? stats.avg_score.toFixed(1) : "—" },
          ].map((s) => (
            <Card key={s.label}><CardContent className="p-5">
              <p className="text-caption text-muted-foreground">{s.label}</p>
              <p className="text-heading-2 mt-1">{s.value ?? "—"}</p>
            </CardContent></Card>
          ))}
        </div>
      )}

      {stats?.by_type && Object.keys(stats.by_type).length > 0 && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-4">{isAr ? "الجلسات حسب النوع" : "Sessions by Type"}</h3>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            {Object.entries(stats.by_type as Record<string, number>).map(([type, count]) => (
              <div key={type} className="flex items-center justify-between p-3 rounded-lg bg-muted/50">
                <span className="text-caption capitalize">{type.replace(/_/g, " ")}</span>
                <Badge variant="secondary">{String(count)}</Badge>
              </div>
            ))}
          </div>
        </CardContent></Card>
      )}

      {stats?.recent_sessions?.length > 0 && (
        <Card><CardContent className="p-5">
          <h3 className="text-body font-medium mb-4">{isAr ? "أحدث الجلسات" : "Recent Sessions"}</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-caption">
              <thead><tr className="border-b">
                <th className="text-start p-3 font-medium">{isAr ? "المستخدم" : "User"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "النوع" : "Type"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الحالة" : "Status"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "الدرجة" : "Score"}</th>
                <th className="text-start p-3 font-medium">{isAr ? "بدأت" : "Started"}</th>
              </tr></thead>
              <tbody>
                {stats.recent_sessions.map((s: any, i: number) => (
                  <tr key={s.id || i} className="border-b last:border-0">
                    <td className="p-3">{s.user_email}</td>
                    <td className="p-3"><Badge variant="outline" className="text-[10px]">{s.interview_type}</Badge></td>
                    <td className="p-3"><Badge variant={s.status === "completed" ? "default" : "secondary"} className="text-[10px]">{s.status}</Badge></td>
                    <td className="p-3">{s.overall_score != null ? s.overall_score.toFixed(1) : "—"}</td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {s.started_at ? formatDistanceToNow(new Date(s.started_at), { addSuffix: true, locale: isAr ? arLocale : undefined }) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent></Card>
      )}
    </div>
  );
}
