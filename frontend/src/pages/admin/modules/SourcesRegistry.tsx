import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  SOURCE_KINDS, createSource, editSource, listSources, sourceAction, testSource,
  type SourceInput, type SourceRow,
} from "@/services/adminSources";
import { ReasonDialog, StateBox, errorText, useIsAr, when } from "./common";

type Action = "pause" | "resume" | "archive" | "run";

const KIND_LABEL: Record<string, [string, string]> = {
  ats_board: ["ATS board", "لوحة ATS"],
  careers_page: ["Careers page", "صفحة وظائف الشركة"],
  feed_api: ["Feed / API", "خلاصة / API"],
  partner: ["Partner", "شريك"],
  aggregator: ["Aggregator (discovery only)", "مجمّع (اكتشاف فقط)"],
  manual_import: ["Manual import", "استيراد يدوي"],
};

const EMPTY: SourceInput = {
  name: "", url: "", source_kind: "careers_page", schedule_cron: "0 */6 * * *", retry_max: 3,
  max_jobs_per_run: null, max_jobs_per_day: null, max_jobs_per_week: null, crawl_delay_seconds: null,
  rate_limit_override: null, categories: [], locations: [], languages: [], compliance_note: "", notes: "",
};

const list = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);
const num = (v: string) => (v.trim() === "" ? null : Number(v));

function SourceForm({ initial, onDone, editing }: { initial: SourceInput; editing?: string; onDone: () => void }) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [f, setF] = useState<SourceInput>(initial);
  const save = useMutation({
    mutationFn: () => (editing ? editSource(editing, f) : createSource(f)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin", "sources"] });
      onDone();
    },
  });
  const set = (k: keyof SourceInput, v: unknown) => setF((p) => ({ ...p, [k]: v }));
  const field = (k: keyof SourceInput, en: string, ar: string, kind: "text" | "num" | "list" = "text") => (
    <label className="space-y-1 text-sm">
      <span>{isAr ? ar : en}</span>
      <Input
        value={kind === "list" ? ((f[k] as string[] | undefined) ?? []).join(", ") : String(f[k] ?? "")}
        inputMode={kind === "num" ? "decimal" : undefined}
        onChange={(e) => set(k, kind === "num" ? num(e.target.value) : kind === "list" ? list(e.target.value) : e.target.value)}
      />
    </label>
  );
  return (
    <form
      className="rounded-lg border p-4 space-y-3" dir={isAr ? "rtl" : "ltr"}
      onSubmit={(e) => { e.preventDefault(); save.mutate(); }}
      aria-label={editing ? (isAr ? "تعديل مصدر" : "Edit source") : (isAr ? "إضافة مصدر" : "Add source")}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        {field("name", "Name", "الاسم")}
        {field("url", "Address (URL)", "العنوان (URL)")}
        <label className="space-y-1 text-sm">
          <span>{isAr ? "النوع" : "Type"}</span>
          <select
            className="w-full rounded-md border bg-background px-2 py-2 text-sm" value={f.source_kind ?? ""}
            onChange={(e) => set("source_kind", e.target.value)}
          >
            {SOURCE_KINDS.map((k) => <option key={k} value={k}>{KIND_LABEL[k][isAr ? 1 : 0]}</option>)}
          </select>
        </label>
        {field("ats_platform", "ATS platform", "منصة ATS")}
        {field("connector_version", "Connector version", "إصدار الموصّل")}
        {field("schedule_cron", "Schedule (cron, or \"every 30m\")", "الجدولة (cron أو \"every 30m\")")}
        {field("max_jobs_per_run", "Max jobs per run", "أقصى وظائف لكل تشغيل", "num")}
        {field("max_jobs_per_day", "Max jobs per day", "أقصى وظائف يوميًا", "num")}
        {field("max_jobs_per_week", "Max jobs per week", "أقصى وظائف أسبوعيًا", "num")}
        {field("retry_max", "Retries before dead-letter", "المحاولات قبل القائمة الميتة", "num")}
        {field("rate_limit_override", "Rate limit (requests/min)", "حد الطلبات (في الدقيقة)", "num")}
        {field("crawl_delay_seconds", "Crawl delay (seconds)", "تأخير الزحف (ثوانٍ)", "num")}
        {field("categories", "Categories (comma separated)", "الفئات (مفصولة بفواصل)", "list")}
        {field("locations", "Locations", "المواقع", "list")}
        {field("languages", "Languages", "اللغات", "list")}
        {field("country", "Country", "البلد")}
        {field("permitted_scope", "Permitted scope", "النطاق المسموح")}
        {field("compliance_note", "Compliance note (terms / robots)", "ملاحظة الامتثال (الشروط / robots)")}
        {field("notes", "Notes", "ملاحظات")}
      </div>
      {save.error && <p role="alert" className="text-sm text-destructive">{errorText(save.error)}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>{isAr ? "حفظ" : "Save"}</Button>
        <Button type="button" variant="outline" onClick={onDone}>{isAr ? "إلغاء" : "Cancel"}</Button>
      </div>
    </form>
  );
}

export default function SourcesRegistry() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [form, setForm] = useState<{ row?: SourceRow } | null>(null);
  const [pending, setPending] = useState<{ row: SourceRow; action: Action } | null>(null);
  const [probe, setProbe] = useState<Record<string, string>>({});
  const query = useQuery({
    queryKey: ["admin", "sources", status, q],
    queryFn: () => listSources({ ...(status ? { status } : {}), ...(q ? { q } : {}) }),
  });
  const rows = query.data?.results ?? [];

  const test = useMutation({
    mutationFn: (row: SourceRow) => testSource(row.uuid),
    onSuccess: (r, row) => {
      const robots = r.robots_allowed === true ? (isAr ? "robots: مسموح" : "robots: allowed")
        : r.robots_allowed === false ? (isAr ? "robots: ممنوع" : "robots: blocked") : (isAr ? "robots: غير معروف" : "robots: unknown");
      setProbe((p) => ({ ...p, [row.uuid]: `${robots} · ${isAr ? "وظائف" : "jobs"}: ${r.jobs_found}${r.error ? ` · ${r.error}` : ""}` }));
      qc.invalidateQueries({ queryKey: ["admin", "sources"] });
    },
  });

  const LABEL: Record<Action, [string, string]> = {
    pause: ["Pause", "إيقاف مؤقت"], resume: ["Resume", "استئناف"], archive: ["Archive", "أرشفة"], run: ["Run now", "تشغيل الآن"],
  };
  const EFFECT: Record<Action, [string, string]> = {
    pause: ["The source stops running on its schedule.", "يتوقف المصدر عن العمل حسب جدوله."],
    resume: ["The source runs on its schedule again (compliance check applies).", "يعود المصدر للعمل حسب جدوله (مع فحص الامتثال)."],
    archive: ["The source is switched off and hidden from the default list.", "يُوقف المصدر ويُخفى من القائمة الافتراضية."],
    run: ["One run of this source is queued now.", "يُجدول تشغيل واحد لهذا المصدر الآن."],
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          aria-label={isAr ? "بحث" : "Search"} className="max-w-xs" value={q} onChange={(e) => setQ(e.target.value)}
          placeholder={isAr ? "ابحث بالاسم أو النطاق" : "Search name or domain"}
        />
        <select
          aria-label={isAr ? "الحالة" : "Status"} value={status} onChange={(e) => setStatus(e.target.value)}
          className="rounded-md border bg-background px-2 py-2 text-sm"
        >
          <option value="">{isAr ? "غير المؤرشفة" : "Not archived"}</option>
          <option value="active">{isAr ? "نشطة" : "Active"}</option>
          <option value="paused">{isAr ? "متوقفة" : "Paused"}</option>
          <option value="archived">{isAr ? "مؤرشفة" : "Archived"}</option>
          <option value="all">{isAr ? "الكل" : "All"}</option>
        </select>
        <Button onClick={() => setForm({})}>{isAr ? "إضافة مصدر" : "Add source"}</Button>
      </div>

      {form && (
        <SourceForm
          key={form.row?.uuid ?? "new"} editing={form.row?.uuid} onDone={() => setForm(null)}
          initial={form.row ? { ...form.row } : EMPTY}
        />
      )}

      <StateBox loading={query.isLoading} error={query.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد مصادر." : "No sources."}>
        <ul className="space-y-3">
          {rows.map((s) => (
            <li key={s.uuid} className="rounded-lg border p-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium">{s.name}</span>
                <Badge variant={s.status === "active" ? "default" : "outline"}>
                  {s.status === "active" ? (isAr ? "نشط" : "active") : s.status === "paused" ? (isAr ? "متوقف" : "paused") : (isAr ? "مؤرشف" : "archived")}
                </Badge>
                {s.source_kind && <Badge variant="outline">{KIND_LABEL[s.source_kind]?.[isAr ? 1 : 0]}</Badge>}
                <span className="text-xs text-muted-foreground" dir="ltr">{s.domain}</span>
              </div>
              <p className="text-xs text-muted-foreground">
                {isAr ? "آخر تشغيل" : "Last run"}: {when(s.last_run_at)} ({s.last_run_status}) ·{" "}
                {isAr ? "آخر نجاح" : "Last success"}: {when(s.last_success_at)} ·{" "}
                {isAr ? "التشغيل القادم" : "Next run"}: {when(s.next_run_at)} · {isAr ? "الأخطاء" : "errors"}: {s.error_count}
              </p>
              {s.last_error && <p className="text-xs text-destructive">{s.last_error}</p>}
              {probe[s.uuid] && <p role="status" className="text-xs">{probe[s.uuid]}</p>}
              <div className="flex flex-wrap gap-2">
                {s.status !== "archived" && (
                  <Button size="sm" variant="outline" onClick={() => setForm({ row: s })}>{isAr ? "تعديل" : "Edit"}</Button>
                )}
                {s.status !== "archived" && (
                  <Button size="sm" variant="outline" disabled={test.isPending} onClick={() => test.mutate(s)}>
                    {isAr ? "اختبار" : "Test"}
                  </Button>
                )}
                {s.status === "active" && <Button size="sm" variant="outline" onClick={() => setPending({ row: s, action: "pause" })}>{LABEL.pause[isAr ? 1 : 0]}</Button>}
                {s.status !== "active" && <Button size="sm" variant="outline" onClick={() => setPending({ row: s, action: "resume" })}>{LABEL.resume[isAr ? 1 : 0]}</Button>}
                {s.status !== "archived" && <Button size="sm" variant="outline" onClick={() => setPending({ row: s, action: "run" })}>{LABEL.run[isAr ? 1 : 0]}</Button>}
                {s.status !== "archived" && <Button size="sm" variant="outline" onClick={() => setPending({ row: s, action: "archive" })}>{LABEL.archive[isAr ? 1 : 0]}</Button>}
              </div>
            </li>
          ))}
        </ul>
      </StateBox>
      {test.error && <p role="alert" className="text-sm text-destructive">{errorText(test.error)}</p>}

      <ReasonDialog
        open={!!pending}
        title={pending ? `${LABEL[pending.action][isAr ? 1 : 0]}: ${pending.row.name}` : ""}
        effect={pending ? EFFECT[pending.action][isAr ? 1 : 0] : undefined}
        confirmLabel={pending ? LABEL[pending.action][isAr ? 1 : 0] : ""}
        onClose={() => setPending(null)}
        onConfirm={async (reason) => {
          if (!pending) return;
          await sourceAction(pending.row.uuid, pending.action, reason);
          qc.invalidateQueries({ queryKey: ["admin", "sources"] });
          qc.invalidateQueries({ queryKey: ["admin", "scraping"] });
        }}
      />
    </div>
  );
}
