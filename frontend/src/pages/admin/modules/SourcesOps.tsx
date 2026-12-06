import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  deadLetterAction, getGlobalQuota, getQueue, listDeadLetters, listRuns, setGlobalQuota, type DeadLetter,
} from "@/services/adminSources";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-lg border p-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-xl font-semibold">{value}</div>
    </div>
  );
}

function QuotaBox() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "scraping", "quota"], queryFn: getGlobalQuota });
  const [value, setValue] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const shown = value ?? String(q.data?.global_max_jobs_per_day ?? "");
  return (
    <div className="rounded-lg border p-4 space-y-2">
      <h3 className="font-medium">{isAr ? "الحصة اليومية العامة" : "Global daily quota"}</h3>
      <StateBox loading={q.isLoading} error={q.error}>
        <p className="text-xs text-muted-foreground">
          {isAr ? "المستخدم اليوم" : "Used today"}: {q.data?.global_used_today ?? "—"}
        </p>
        <div className="flex gap-2">
          <Input
            aria-label={isAr ? "أقصى وظائف يوميًا لكل المصادر" : "Max jobs per day, all sources"} className="max-w-[10rem]"
            inputMode="numeric" value={shown} onChange={(e) => setValue(e.target.value)}
          />
          <Button variant="outline" onClick={() => setOpen(true)}>{isAr ? "حفظ" : "Save"}</Button>
        </div>
      </StateBox>
      <ReasonDialog
        open={open} title={isAr ? "تغيير الحصة العامة" : "Change global quota"} confirmLabel={isAr ? "حفظ" : "Save"}
        effect={isAr ? "الحصة الفارغة تعني بلا حد." : "An empty value removes the cap."}
        onClose={() => setOpen(false)}
        onConfirm={async (reason) => {
          await setGlobalQuota(shown.trim() === "" ? null : Number(shown), reason);
          setValue(null);
          qc.invalidateQueries({ queryKey: ["admin", "scraping", "quota"] });
        }}
      />
    </div>
  );
}

function DeadLetters() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "scraping", "dl"], queryFn: () => listDeadLetters("pending") });
  const [acting, setActing] = useState<{ d: DeadLetter; action: "retry" | "dismiss" } | null>(null);
  const rows = q.data?.results ?? [];
  return (
    <div className="space-y-2">
      <h3 className="font-medium">{isAr ? "القائمة الميتة" : "Dead-letter list"}</h3>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد تشغيلات فاشلة بانتظار القرار." : "No failed runs waiting."}>
        <ul className="space-y-2">
          {rows.map((d) => (
            <li key={d.uuid} className="rounded-lg border p-3 space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{d.source}</span>
                <Badge variant="outline">{isAr ? "محاولات" : "attempts"}: {d.attempts}</Badge>
                <span className="text-xs text-muted-foreground">{when(d.created_at)}</span>
              </div>
              <p className="text-xs text-destructive break-words">{d.error}</p>
              <div className="flex gap-2">
                <Button size="sm" onClick={() => setActing({ d, action: "retry" })}>{isAr ? "إعادة المحاولة" : "Retry"}</Button>
                <Button size="sm" variant="outline" onClick={() => setActing({ d, action: "dismiss" })}>{isAr ? "تجاهل" : "Dismiss"}</Button>
              </div>
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={!!acting}
        title={acting ? `${acting.action === "retry" ? (isAr ? "إعادة المحاولة" : "Retry") : (isAr ? "تجاهل" : "Dismiss")}: ${acting.d.source}` : ""}
        confirmLabel={acting?.action === "retry" ? (isAr ? "إعادة المحاولة" : "Retry") : (isAr ? "تجاهل" : "Dismiss")}
        onClose={() => setActing(null)}
        onConfirm={async (reason) => {
          if (!acting) return;
          await deadLetterAction(acting.d.uuid, acting.action, reason);
          qc.invalidateQueries({ queryKey: ["admin", "scraping"] });
        }}
      />
    </div>
  );
}

function History() {
  const isAr = useIsAr();
  const [failed, setFailed] = useState(false);
  const q = useQuery({
    queryKey: ["admin", "scraping", "runs", failed],
    queryFn: () => listRuns(failed ? { failed: "1" } : {}),
  });
  const rows = q.data?.results ?? [];
  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <h3 className="font-medium">{isAr ? "سجل التشغيل" : "Run history"}</h3>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={failed} onChange={(e) => setFailed(e.target.checked)} />
          {isAr ? "الفاشلة فقط" : "Failed only"}
        </label>
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد تشغيلات." : "No runs yet."}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-start text-muted-foreground">
                <th className="p-2 text-start">{isAr ? "المصدر" : "Source"}</th>
                <th className="p-2 text-start">{isAr ? "البدء" : "Started"}</th>
                <th className="p-2 text-start">{isAr ? "المجلوبة" : "Fetched"}</th>
                <th className="p-2 text-start">{isAr ? "جديدة" : "New"}</th>
                <th className="p-2 text-start">{isAr ? "مكررة" : "Dupes"}</th>
                <th className="p-2 text-start">{isAr ? "أخطاء" : "Errors"}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.uuid} className="border-t">
                  <td className="p-2">{r.source}</td>
                  <td className="p-2">{when(r.started_at)}</td>
                  <td className="p-2">{r.fetched}</td>
                  <td className="p-2">{r.created}</td>
                  <td className="p-2">{r.duplicates}</td>
                  <td className="p-2">{r.errors > 0 ? <Badge variant="destructive">{r.errors}</Badge> : 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </StateBox>
    </div>
  );
}

export default function SourcesOps() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "scraping", "queue"], queryFn: getQueue, refetchInterval: 15000 });
  const d = q.data;
  return (
    <div className="space-y-6">
      <StateBox loading={q.isLoading} error={q.error}>
        {d && (
          <div className="space-y-3">
            {!d.scraping_enabled && (
              <p role="alert" className="rounded-md border border-destructive/40 p-3 text-sm">
                {isAr ? "الجمع متوقف حاليًا." : "Scraping is stopped right now."}
              </p>
            )}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Stat label={isAr ? "قيد التشغيل" : "Running"} value={d.counts.running} />
              <Stat label={isAr ? "إعادة محاولة" : "Retrying"} value={d.counts.retrying} />
              <Stat label={isAr ? "قائمة ميتة" : "Dead-letter"} value={d.counts.dead_letter} />
              <Stat label={isAr ? "مصادر نشطة / متوقفة" : "Active / paused"} value={`${d.counts.active_sources} / ${d.counts.paused_sources}`} />
            </div>
            <p className="text-sm text-muted-foreground">
              {d.workers.available
                ? `${isAr ? "العمال" : "Workers"}: ${d.workers.names.length} · ${isAr ? "نشط" : "active"} ${d.workers.active} · ${isAr ? "في الطابور" : "queued"} ${d.workers.queued}`
                : isAr ? "لا يوجد عامل يرد حاليًا." : "No worker is answering right now."}
            </p>
            {d.retrying.length > 0 && (
              <ul className="text-sm">
                {d.retrying.map((s) => (
                  <li key={s.uuid}>{s.name}: {s.error_count} {isAr ? "أخطاء متتالية" : "failures in a row"}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </StateBox>
      {q.error ? <p className="sr-only">{errorText(q.error)}</p> : null}
      <QuotaBox />
      <DeadLetters />
      <History />
    </div>
  );
}
