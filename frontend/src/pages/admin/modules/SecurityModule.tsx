import { useState, useEffect } from "react";
import { ScrollText, Loader2, Lock, Activity } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { fetchActivityLogs } from "@/hooks/use-admin-stats";
import { apiRequest } from "@/services/client";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";
import { useIsAr } from "./common";

export function GdprDashboardTab({ logs, logsLoading }: { logs: any[]; logsLoading: boolean }) {
  const [gdprData, setGdprData] = useState<any>(null);
  const [gdprLoading, setGdprLoading] = useState(true);
  const isAr = useIsAr();

  useEffect(() => {
    apiRequest<any>("/admin-api/gdpr/dashboard/")
      .then(setGdprData)
      .catch(() => null)
      .finally(() => setGdprLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Lock className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "الأمان والامتثال" : "Security & Compliance"}</h2>
      </div>

      {/* GDPR Dashboard */}
      {gdprLoading ? (
        <div className="flex justify-center py-6"><Loader2 className="h-5 w-5 animate-spin text-muted-foreground" /></div>
      ) : gdprData ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Object.entries(gdprData).map(([key, value]) => (
            <Card key={key}>
              <CardContent className="p-5">
                <p className="text-caption text-muted-foreground capitalize">{key.replace(/_/g, " ")}</p>
                <p className="text-heading-2 mt-1">{typeof value === "object" ? JSON.stringify(value) : String(value)}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <Card><CardContent className="p-5 text-center">
          <p className="text-caption text-muted-foreground">{isAr ? "بيانات لوحة GDPR غير متاحة" : "GDPR dashboard data unavailable"}</p>
        </CardContent></Card>
      )}

      {/* Activity Logs (moved from old logs tab) */}
      <div className="space-y-4">
        <h3 className="text-body font-medium">{isAr ? "سجلات النشاط" : "Activity Logs"}</h3>
        {logsLoading ? (
          <div className="flex justify-center py-12">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : logs.length === 0 ? (
          <Card>
            <CardContent className="p-8 text-center">
              <ScrollText className="h-8 w-8 text-muted-foreground mx-auto mb-2" />
              <p className="text-body text-muted-foreground">{isAr ? "لا توجد سجلات نشاط بعد" : "No activity logs recorded yet"}</p>
            </CardContent>
          </Card>
        ) : (
          <Card>
            <div className="overflow-x-auto">
              <table className="w-full text-caption">
                <thead>
                  <tr className="border-b">
                    <th className="text-start p-3 font-medium">{isAr ? "الإجراء" : "Action"}</th>
                    <th className="text-start p-3 font-medium">{isAr ? "الكيان" : "Entity"}</th>
                    <th className="text-start p-3 font-medium">{isAr ? "التفاصيل" : "Details"}</th>
                    <th className="text-start p-3 font-medium">{isAr ? "الوقت" : "When"}</th>
                  </tr>
                </thead>
                <tbody>
                  {logs.map((log: any) => (
                    <tr key={log.id} className="border-b last:border-0">
                      <td className="p-3">
                        <Badge variant="outline" className="text-[10px]">{log.action}</Badge>
                      </td>
                      <td className="p-3 text-muted-foreground">
                        {log.entity_type || "—"}
                      </td>
                      <td className="p-3 text-muted-foreground truncate max-w-[200px]">
                        {log.details ? JSON.stringify(log.details).slice(0, 80) : "—"}
                      </td>
                      <td className="p-3 text-muted-foreground whitespace-nowrap">
                        {formatDistanceToNow(new Date(log.created_at), { addSuffix: true, locale: isAr ? arLocale : undefined })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}

export default function SecurityModule() {
  const [logs, setLogs] = useState<any[]>([]);
  const [logsLoading, setLogsLoading] = useState(true);
  useEffect(() => {
    fetchActivityLogs(1).then(setLogs).catch(() => {}).finally(() => setLogsLoading(false));
  }, []);
  return <GdprDashboardTab logs={logs} logsLoading={logsLoading} />;
}
