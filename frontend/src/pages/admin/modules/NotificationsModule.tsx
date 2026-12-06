import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { listNotifications, notificationAction, type AdminNotification } from "@/services/adminPlane";
import { ReasonDialog, StateBox, useIsAr, when, word } from "./common";

const SEVERITY_CLASS: Record<string, string> = {
  critical: "bg-destructive text-destructive-foreground",
  high: "bg-warning text-warning-foreground",
  warning: "bg-secondary text-secondary-foreground",
  info: "bg-muted text-muted-foreground",
};

export default function NotificationsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [status, setStatus] = useState("active");
  const [resolving, setResolving] = useState<AdminNotification | null>(null);
  const q = useQuery({ queryKey: ["admin", "notifications", status], queryFn: () => listNotifications({ status }) });

  const act = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) => notificationAction(id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin", "notifications"] });
      qc.invalidateQueries({ queryKey: ["admin", "summary"] });
    },
  });

  const rows = q.data?.results ?? [];
  return (
    <section aria-labelledby="alerts-h" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="alerts-h" className="text-lg font-semibold">{isAr ? "التنبيهات" : "Alerts"}</h2>
        <select
          aria-label={isAr ? "الحالة" : "Status"} value={status} onChange={(e) => setStatus(e.target.value)}
          className="rounded-md border bg-background px-2 py-1 text-sm"
        >
          <option value="active">{isAr ? "نشطة" : "Active"}</option>
          <option value="open">{isAr ? "مفتوحة" : "Open"}</option>
          <option value="snoozed">{isAr ? "مؤجلة" : "Snoozed"}</option>
          <option value="resolved">{isAr ? "تم حلها" : "Resolved"}</option>
          <option value="all">{isAr ? "الكل" : "All"}</option>
        </select>
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد تنبيهات." : "No alerts."}>
        <ul className="space-y-3">
          {rows.map((n) => (
            <li key={n.id} className="rounded-lg border p-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge className={SEVERITY_CLASS[n.severity]}>{word(n.severity, isAr)}</Badge>
                <Badge variant="outline">{word(n.category, isAr)}</Badge>
                <Badge variant="outline">{word(n.status, isAr)}</Badge>
                <span className="font-medium">{n.title}</span>
                {n.count > 1 && <span className="text-xs text-muted-foreground">×{n.count}</span>}
              </div>
              {n.body && <p className="text-sm text-muted-foreground">{n.body}</p>}
              <p className="text-xs text-muted-foreground">
                {when(n.last_seen)}{n.assignee ? ` · ${n.assignee}` : ""}
              </p>
              {n.notes.map((x, i) => (
                <p key={i} className="text-xs border-s-2 ps-2">{x.by}: {x.text}</p>
              ))}
              {n.status !== "resolved" && (
                <div className="flex flex-wrap gap-2">
                  {n.status === "open" && (
                    <Button size="sm" variant="outline" onClick={() => act.mutate({ id: n.id, body: { action: "ack" } })}>
                      {isAr ? "استلمت" : "Acknowledge"}
                    </Button>
                  )}
                  <Button size="sm" variant="outline" onClick={() => act.mutate({ id: n.id, body: { action: "snooze", hours: 24 } })}>
                    {isAr ? "تأجيل 24 ساعة" : "Snooze 24 h"}
                  </Button>
                  <Button size="sm" onClick={() => setResolving(n)}>{isAr ? "تم الحل" : "Resolve"}</Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </StateBox>
      {act.error && <p role="alert" className="text-sm text-destructive">{String((act.error as Error).message)}</p>}
      <ReasonDialog
        open={!!resolving}
        title={isAr ? "حل التنبيه" : "Resolve alert"}
        confirmLabel={isAr ? "تم الحل" : "Resolve"}
        onClose={() => setResolving(null)}
        onConfirm={async (note) => {
          if (resolving) await act.mutateAsync({ id: resolving.id, body: { action: "resolve", note } });
        }}
      />
    </section>
  );
}
