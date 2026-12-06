import { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { useTheme } from "@/hooks/use-theme";
import { ApiError } from "@/services/client";
import { fetchAuditEvents, type AuditEvent, type AuditFilters, type AuditPage } from "@/services/audit";

/**
 * O19-11.3 / CAR-ADM-03: read-only audit log screen on GET /admin-api/audit/.
 * Filters: actor, action, result, from, to (plain dates). No write action.
 * A 403 (no audit.view) and a 400 (bad dates) get their own message.
 */

const T = {
  en: {
    title: "Audit log",
    hint: "Every admin write, denied request and failed admin login. Read only.",
    actor: "Actor email",
    action: "Action contains",
    result: "Result",
    any: "Any",
    allowed: "Allowed",
    denied: "Denied",
    error: "Error",
    from: "From",
    to: "To",
    apply: "Apply filters",
    clear: "Clear",
    time: "Time",
    status: "Status",
    ip: "IP",
    empty: "No audit events match these filters.",
    forbidden: "You do not have permission to view the audit log (audit.view).",
    badDates: "Check the dates: use YYYY-MM-DD, and From must not be after To.",
    failed: "Could not load the audit log.",
    retry: "Retry",
    prev: "Previous",
    next: "Next",
    page: (p: number, n: number, c: number) => `Page ${p} of ${n} (${c} events)`,
    system: "system",
  },
  ar: {
    title: "سجل التدقيق",
    hint: "كل عملية كتابة إدارية، وكل طلب مرفوض، وكل محاولة دخول إداري فاشلة. للقراءة فقط.",
    actor: "بريد المنفّذ",
    action: "الإجراء يحتوي على",
    result: "النتيجة",
    any: "الكل",
    allowed: "مسموح",
    denied: "مرفوض",
    error: "خطأ",
    from: "من",
    to: "إلى",
    apply: "تطبيق المرشحات",
    clear: "مسح",
    time: "الوقت",
    status: "الحالة",
    ip: "عنوان IP",
    empty: "لا توجد أحداث تدقيق تطابق هذه المرشحات.",
    forbidden: "ليست لديك صلاحية عرض سجل التدقيق (audit.view).",
    badDates: "تحقق من التواريخ: استخدم الصيغة YYYY-MM-DD، ويجب ألا يكون تاريخ البداية بعد تاريخ النهاية.",
    failed: "تعذّر تحميل سجل التدقيق.",
    retry: "إعادة المحاولة",
    prev: "السابق",
    next: "التالي",
    page: (p: number, n: number, c: number) => `الصفحة ${p} من ${n} (${c} حدث)`,
    system: "النظام",
  },
};

type LoadError = "forbidden" | "badDates" | "failed" | null;

const EMPTY: AuditFilters = { actor: "", action: "", result: "", from: "", to: "" };

/** `target` narrows the log to one record (for example company:5); the filters still apply on top. */
export function AdminAuditLog({ target }: { target?: string } = {}) {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = isAr ? T.ar : T.en;

  const [draft, setDraft] = useState<AuditFilters>(EMPTY);
  const [filters, setFilters] = useState<AuditFilters>(EMPTY);
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<LoadError>(null);

  const load = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchAuditEvents({ ...filters, ...(target ? { target } : {}), page })
      .then(setData)
      .catch((err: unknown) => {
        setData(null);
        const code = err instanceof ApiError ? err.status : 0;
        setError(code === 403 || code === 401 ? "forbidden" : code === 400 ? "badDates" : "failed");
      })
      .finally(() => setLoading(false));
  }, [filters, page, target]);

  useEffect(() => {
    load();
  }, [load]);

  const apply = () => {
    setPage(1);
    setFilters({ ...draft });
  };
  const clear = () => {
    setDraft(EMPTY);
    setPage(1);
    setFilters(EMPTY);
  };

  const resultLabel = (r: string) => (r === "allowed" ? t.allowed : r === "denied" ? t.denied : t.error);
  const resultVariant = (r: string) => (r === "allowed" ? "secondary" : r === "denied" ? "destructive" : "outline");
  const when = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(isAr ? "ar-EG" : "en-GB");
  };

  return (
    <section className="space-y-4" dir={isAr ? "rtl" : "ltr"} aria-labelledby="audit-log-title">
      <div>
        <h2 id="audit-log-title" className="text-heading-3">{t.title}</h2>
        <p className="text-caption text-muted-foreground">{t.hint}</p>
      </div>

      <form
        className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end"
        onSubmit={(e) => {
          e.preventDefault();
          apply();
        }}
      >
        <label className="text-caption space-y-1">
          <span>{t.actor}</span>
          <Input value={draft.actor} onChange={(e) => setDraft({ ...draft, actor: e.target.value })} />
        </label>
        <label className="text-caption space-y-1">
          <span>{t.action}</span>
          <Input value={draft.action} onChange={(e) => setDraft({ ...draft, action: e.target.value })} />
        </label>
        <label className="text-caption space-y-1">
          <span>{t.result}</span>
          <select
            className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground"
            value={draft.result}
            onChange={(e) => setDraft({ ...draft, result: e.target.value })}
          >
            <option value="">{t.any}</option>
            <option value="allowed">{t.allowed}</option>
            <option value="denied">{t.denied}</option>
            <option value="error">{t.error}</option>
          </select>
        </label>
        <label className="text-caption space-y-1">
          <span>{t.from}</span>
          <Input type="date" value={draft.from} onChange={(e) => setDraft({ ...draft, from: e.target.value })} />
        </label>
        <label className="text-caption space-y-1">
          <span>{t.to}</span>
          <Input type="date" value={draft.to} onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
        </label>
        <div className="flex gap-2 sm:col-span-2 lg:col-span-5">
          <Button type="submit">{t.apply}</Button>
          <Button type="button" variant="outline" onClick={clear}>{t.clear}</Button>
        </div>
      </form>

      {loading && (
        <div className="flex justify-center py-8" aria-busy="true">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      )}

      {!loading && error && (
        <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 text-foreground p-4 space-y-2">
          <p>{t[error]}</p>
          {error === "failed" && (
            <Button type="button" variant="outline" size="sm" onClick={load}>{t.retry}</Button>
          )}
        </div>
      )}

      {!loading && !error && data && data.results.length === 0 && (
        <p className="text-body text-muted-foreground py-6">{t.empty}</p>
      )}

      {!loading && !error && data && data.results.length > 0 && (
        <>
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-muted-foreground">
                <tr>
                  <th scope="col" className="p-2 text-start font-medium">{t.time}</th>
                  <th scope="col" className="p-2 text-start font-medium">{t.actor}</th>
                  <th scope="col" className="p-2 text-start font-medium">{t.action}</th>
                  <th scope="col" className="p-2 text-start font-medium">{t.result}</th>
                  <th scope="col" className="p-2 text-start font-medium">{t.status}</th>
                  <th scope="col" className="p-2 text-start font-medium">{t.ip}</th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((ev: AuditEvent) => (
                  <tr key={ev.id} className="border-t align-top">
                    <td className="p-2 whitespace-nowrap">{when(ev.created_at)}</td>
                    <td className="p-2 break-all"><bdi>{ev.actor_email || t.system}</bdi></td>
                    <td className="p-2 break-all">
                      <bdi>{ev.action}</bdi>
                      {ev.reason && <div className="text-caption text-muted-foreground"><bdi>{ev.reason}</bdi></div>}
                    </td>
                    <td className="p-2"><Badge variant={resultVariant(ev.result)}>{resultLabel(ev.result)}</Badge></td>
                    <td className="p-2"><bdi>{ev.status_code ?? "—"}</bdi></td>
                    <td className="p-2"><bdi>{ev.ip || "—"}</bdi></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-caption text-muted-foreground">
              {t.page(data.current_page, data.total_pages, data.count)}
            </span>
            <div className="flex gap-2">
              <Button type="button" variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t.prev}</Button>
              <Button type="button" variant="outline" size="sm" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{t.next}</Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
