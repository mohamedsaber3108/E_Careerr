import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bell, Send } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { getAdminMe } from "@/services/adminPlane";
import { apiRequest } from "@/services/client";
import { StateBox, errorText, num, useIsAr, when } from "./common";

/**
 * User notification statistics and broadcast, moved out of the classic admin dashboard (spec 01 task 5,
 * NotificationsTab). Same endpoints: GET /admin-api/notifications/stats/ and POST /admin-api/notifications/broadcast/.
 * The console module `notifications` is the staff alert inbox, a different screen. The broadcast form shows only
 * for staff who hold notifications.manage (the server checks it too).
 */
interface Stats {
  total_notifications?: number;
  unread_count?: number;
  by_type?: Record<string, number>;
  recent_notifications?: { id?: number; user_email: string; title: string; type?: string; is_read?: boolean; created_at?: string }[];
}

export default function LegacyNotificationCenterModule() {
  const isAr = useIsAr();
  const me = useQuery({ queryKey: ["admin", "me"], queryFn: getAdminMe });
  const q = useQuery({ queryKey: ["admin", "notification-stats"], queryFn: () => apiRequest<Stats>("/admin-api/notifications/stats/") });
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const s = q.data;
  const canBroadcast = !!me.data?.permissions.includes("notifications.manage");

  const send = async () => {
    setBusy(true);
    setNote(null);
    try {
      const res = await apiRequest<{ sent_to?: number }>("/admin-api/notifications/broadcast/", {
        method: "POST", body: { title, body: message },
      });
      setTitle("");
      setMessage("");
      setNote({ ok: true, text: isAr ? `أُرسل التنبيه إلى ${res?.sent_to != null ? num(res.sent_to, true) : "الجميع"} مستخدم` : `Broadcast sent to ${res?.sent_to ?? "all"} users` });
    } catch (e) {
      setNote({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="nc-h" className="space-y-4">
      <div className="flex items-center gap-3">
        <Bell className="h-5 w-5 text-primary" aria-hidden="true" />
        <h2 id="nc-h" className="text-lg font-semibold">{isAr ? "إشعارات المستخدمين" : "User notifications"}</h2>
      </div>

      {canBroadcast && (
        <Card><CardContent className="space-y-3 p-5">
          <h3 className="font-medium">{isAr ? "إرسال إشعار جماعي" : "Broadcast notification"}</h3>
          <p className="text-xs text-muted-foreground">{isAr ? "يُرسل إلى كل المستخدمين النشطين." : "Sent to all active users."}</p>
          <div className="max-w-lg space-y-3">
            <Input aria-label={isAr ? "عنوان الإشعار" : "Notification title"} value={title}
              onChange={(e) => setTitle(e.target.value)} placeholder={isAr ? "عنوان الإشعار" : "Notification title"} />
            <Input aria-label={isAr ? "نص الإشعار" : "Notification message"} value={message}
              onChange={(e) => setMessage(e.target.value)} placeholder={isAr ? "نص الإشعار" : "Notification message"} />
            <Button disabled={!title.trim() || busy} onClick={send} className="gap-1">
              <Send className="h-4 w-4 rtl:rotate-180" aria-hidden="true" /> {isAr ? "إرسال" : "Send broadcast"}
            </Button>
            {note && <p role={note.ok ? "status" : "alert"} className={`text-sm ${note.ok ? "" : "text-destructive"}`}>{note.text}</p>}
          </div>
        </CardContent></Card>
      )}

      <StateBox loading={q.isLoading} error={q.error}>
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          {[
            { label: isAr ? "إجمالي الإشعارات" : "Total notifications", value: s?.total_notifications },
            { label: isAr ? "غير المقروءة" : "Unread", value: s?.unread_count },
          ].map((c) => (
            <Card key={c.label}><CardContent className="p-5">
              <p className="text-xs text-muted-foreground">{c.label}</p>
              <p className="mt-1 text-2xl font-semibold">{c.value != null ? num(c.value, isAr) : "—"}</p>
            </CardContent></Card>
          ))}
        </div>
        {s?.by_type && Object.keys(s.by_type).length > 0 && (
          <Card><CardContent className="space-y-2 p-5">
            <h3 className="font-medium">{isAr ? "حسب النوع" : "By type"}</h3>
            {Object.entries(s.by_type).map(([type, count]) => (
              <div key={type} className="flex items-center justify-between border-b py-2 last:border-0">
                <span className="text-sm capitalize">{(type || "unknown").replace(/_/g, " ")}</span>
                <Badge variant="secondary">{num(count, isAr)}</Badge>
              </div>
            ))}
          </CardContent></Card>
        )}
        <Card><CardContent className="space-y-2 p-5">
          <h3 className="font-medium">{isAr ? "أحدث الإشعارات" : "Recent notifications"}</h3>
          {(s?.recent_notifications?.length ?? 0) > 0 ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead><tr className="border-b">
                  <th className="p-3 text-start font-medium">{isAr ? "المستخدم" : "User"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "العنوان" : "Title"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "النوع" : "Type"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "مقروء" : "Read"}</th>
                  <th className="p-3 text-start font-medium">{isAr ? "الوقت" : "When"}</th>
                </tr></thead>
                <tbody>
                  {s!.recent_notifications!.map((n, i) => (
                    <tr key={n.id ?? i} className="border-b last:border-0">
                      <td className="p-3"><bdi>{n.user_email}</bdi></td>
                      <td className="max-w-[200px] truncate p-3">{n.title}</td>
                      <td className="p-3"><Badge variant="outline" className="text-[10px]">{n.type || "—"}</Badge></td>
                      <td className="p-3">{n.is_read ? (isAr ? "نعم" : "Yes") : (isAr ? "لا" : "No")}</td>
                      <td className="whitespace-nowrap p-3 text-muted-foreground">{when(n.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">{isAr ? "لا توجد إشعارات بعد." : "No notifications yet."}</p>
          )}
        </CardContent></Card>
      </StateBox>
    </section>
  );
}
