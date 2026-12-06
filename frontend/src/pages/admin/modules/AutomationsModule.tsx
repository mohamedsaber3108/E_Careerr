import { useState, useEffect } from "react";
import { Loader2, Zap } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Switch } from "@/components/ui/switch";
import { apiRequest } from "@/services/client";
import { formatDistanceToNow } from "date-fns";
import { ar as arLocale } from "date-fns/locale";
import { useIsAr } from "./common";

export default function CeleryBeatTab() {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const isAr = useIsAr();

  useEffect(() => {
    apiRequest<any>("/admin-api/celery-beat/")
      .then(setData)
      .catch(() => null)
      .finally(() => setLoading(false));
  }, []);

  const handleToggle = async (taskId: number, enabled: boolean) => {
    try {
      await apiRequest<any>(`/admin-api/celery-beat/${taskId}/toggle/`, {
        method: "PATCH",
        body: { enabled },
      });
      setData((prev: any) => ({
        ...prev,
        tasks: prev.tasks.map((t: any) => t.id === taskId ? { ...t, enabled } : t),
      }));
    } catch {
      // ignore
    }
  };

  if (loading) return <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin text-muted-foreground" /></div>;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Zap className="h-5 w-5 text-primary" />
        <h2 className="text-heading-3">{isAr ? "الأتمتة (Celery Beat)" : "Automations (Celery Beat)"}</h2>
      </div>
      {data?.tasks?.length ? (
        <Card>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b">
                  <th className="text-start p-3 font-medium">{isAr ? "المهمة" : "Task"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "الجدولة" : "Schedule"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "آخر تشغيل" : "Last Run"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "عدد التشغيلات" : "Runs"}</th>
                  <th className="text-start p-3 font-medium">{isAr ? "مفعّلة" : "Enabled"}</th>
                </tr>
              </thead>
              <tbody>
                {data.tasks.map((task: any) => (
                  <tr key={task.id} className="border-b last:border-0">
                    <td className="p-3">
                      <p className="font-medium">{task.name}</p>
                      <p className="text-[10px] text-muted-foreground font-mono">{task.task}</p>
                    </td>
                    <td className="p-3 text-muted-foreground font-mono text-xs">{task.schedule}</td>
                    <td className="p-3 text-muted-foreground whitespace-nowrap">
                      {task.last_run_at ? formatDistanceToNow(new Date(task.last_run_at), { addSuffix: true, locale: isAr ? arLocale : undefined }) : isAr ? "أبدًا" : "Never"}
                    </td>
                    <td className="p-3 text-muted-foreground">{task.total_run_count}</td>
                    <td className="p-3">
                      <Switch checked={task.enabled} onCheckedChange={(v) => handleToggle(task.id, v)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      ) : (
        <Card><CardContent className="p-8 text-center">
          <Zap className="h-8 w-8 text-muted-foreground/40 mx-auto mb-2" />
          <p className="text-body text-muted-foreground">{isAr ? "لا توجد مهام دورية" : "No periodic tasks found"}</p>
        </CardContent></Card>
      )}
    </div>
  );
}
