import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, Sparkles, TrendingUp } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { downloadBlob } from "@/services/client";
import { getAdminMe } from "@/services/adminPlane";
import {
  exportSearchTrends, getSearchTrends, summariseSearchTrends, type TrendFilters,
} from "@/services/adminSearchTrends";
import { StateBox, errorText, num, useIsAr, word } from "./common";

/**
 * P01: what job seekers search for, from real search events. Counts of normalised queries only: no person, no IP.
 * A query seen fewer than 3 times in the period is never shown. The AI summary is a draft for the reader, not saved.
 */
const REGIONS: [string, string, string][] = [
  ["", "All regions", "كل المناطق"], ["egypt", "Egypt", "مصر"], ["gulf", "Gulf", "الخليج"],
  ["other", "Other", "أخرى"], ["unknown", "Not stated", "غير محددة"],
];

export default function SearchTrendsModule() {
  const isAr = useIsAr();
  const [f, setF] = useState<TrendFilters>({ days: 7, region: "", language: "" });
  const [err, setErr] = useState<string | null>(null);
  const me = useQuery({ queryKey: ["admin", "me"], queryFn: getAdminMe });
  const q = useQuery({ queryKey: ["admin", "search-trends", f], queryFn: () => getSearchTrends(f) });
  const canAi = !!me.data?.permissions.includes("admin.copilot");
  const d = q.data;

  const exportCsv = useMutation({
    mutationFn: () => exportSearchTrends(f),
    onSuccess: ({ blob, filename }) => { setErr(null); downloadBlob(blob, filename ?? "search-trends.csv"); },
    onError: (e) => setErr(errorText(e)),
  });
  const summary = useMutation({
    mutationFn: () => summariseSearchTrends(f, isAr ? "ar" : "en"),
    onError: (e) => setErr(errorText(e)),
    onSuccess: () => setErr(null),
  });

  const sel = "rounded-md border bg-background px-2 py-2 text-sm";

  return (
    <section aria-labelledby="st-h" className="space-y-4">
      <div className="flex items-center gap-3">
        <TrendingUp className="h-5 w-5 text-primary" aria-hidden="true" />
        <h2 id="st-h" className="text-lg font-semibold">{isAr ? "اتجاهات البحث" : "Search trends"}</h2>
      </div>
      <p className="text-sm text-muted-foreground">
        {isAr
          ? "ما يبحث عنه الباحثون عن عمل، أعداداً فقط. لا تظهر أي مستخدمين أو عناوين IP، ولا تظهر الاستعلامات التي تكررت أقل من 3 مرات."
          : "What job seekers search for, as counts only. No users and no IP addresses, and a query seen fewer than 3 times is never shown."}
      </p>
      <div className="flex flex-wrap items-end gap-2">
        <label className="space-y-1 text-xs">
          <span>{isAr ? "الفترة" : "Period"}</span>
          <select className={`${sel} block`} value={f.days} onChange={(e) => setF({ ...f, days: Number(e.target.value) as 7 | 30 })}>
            <option value={7}>{isAr ? "آخر 7 أيام" : "Last 7 days"}</option>
            <option value={30}>{isAr ? "آخر 30 يوماً" : "Last 30 days"}</option>
          </select>
        </label>
        <label className="space-y-1 text-xs">
          <span>{isAr ? "المنطقة" : "Region"}</span>
          <select className={`${sel} block`} value={f.region} onChange={(e) => setF({ ...f, region: e.target.value })}>
            {REGIONS.map(([v, en, ar]) => <option key={v} value={v}>{isAr ? ar : en}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-xs">
          <span>{isAr ? "اللغة" : "Language"}</span>
          <select className={`${sel} block`} value={f.language} onChange={(e) => setF({ ...f, language: e.target.value })}>
            <option value="">{isAr ? "كل اللغات" : "All languages"}</option>
            <option value="ar">{isAr ? "العربية" : "Arabic"}</option>
            <option value="en">{isAr ? "الإنجليزية" : "English"}</option>
          </select>
        </label>
        <Button variant="outline" className="ms-auto gap-1" disabled={exportCsv.isPending} onClick={() => exportCsv.mutate()}>
          <Download className="h-4 w-4" aria-hidden="true" /> {isAr ? "تصدير CSV" : "Export CSV"}
        </Button>
        {canAi && (
          <Button variant="secondary" className="gap-1" disabled={summary.isPending} onClick={() => summary.mutate()}>
            <Sparkles className="h-4 w-4" aria-hidden="true" />
            {summary.isPending ? (isAr ? "جارٍ التلخيص…" : "Summarising…") : (isAr ? "لخّص بالذكاء الاصطناعي" : "Summarise with AI")}
          </Button>
        )}
      </div>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}

      {summary.data && (
        <Card><CardContent className="space-y-2 p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="bg-primary/10 text-primary">{isAr ? "مسودة ذكاء اصطناعي" : "AI draft"}</Badge>
            <span className="text-xs text-muted-foreground">
              {isAr ? "لك وحدك. لا تُحفظ ولا تُنشر." : "For you only. It is not saved or published."}
            </span>
          </div>
          <div className="whitespace-pre-wrap text-sm" dir="auto">{summary.data.text}</div>
        </CardContent></Card>
      )}

      <StateBox loading={q.isLoading} error={q.error}
        empty={!!d && d.top.length === 0 && d.zero_results.length === 0 && d.rising.length === 0}
        emptyText={isAr ? "لا توجد بيانات بحث كافية لهذه المرشحات." : "Not enough search data for these filters yet."}>
        {d && (
          <>
            <p className="text-xs text-muted-foreground">
              {isAr ? `${num(d.searches, true)} عملية بحث في هذه الفترة` : `${num(d.searches, false)} searches in this period`}
            </p>
            <div className="grid gap-4 lg:grid-cols-3">
              <Card><CardContent className="space-y-2 p-4">
                <h3 className="font-medium">{isAr ? "الأكثر بحثاً" : "Top queries"}</h3>
                {d.top.map((r, i) => (
                  <div key={`${r.query}-${i}`} className="flex items-center justify-between gap-2 border-b py-1.5 text-sm last:border-0">
                    <bdi>{r.query}</bdi>
                    <span className="flex items-center gap-2">
                      {r.zero_results > 0 && <Badge variant="outline">{isAr ? `${num(r.zero_results, true)} بلا نتائج` : `${r.zero_results} no results`}</Badge>}
                      <Badge variant="secondary">{num(r.count, isAr)}</Badge>
                    </span>
                  </div>
                ))}
              </CardContent></Card>
              <Card><CardContent className="space-y-2 p-4">
                <h3 className="font-medium">{isAr ? "بحث بلا نتائج" : "Searches with no results"}</h3>
                {d.zero_results.length === 0 && <p className="text-sm text-muted-foreground">{isAr ? "لا شيء." : "None."}</p>}
                {d.zero_results.map((r, i) => (
                  <div key={`${r.query}-${i}`} className="flex items-center justify-between gap-2 border-b py-1.5 text-sm last:border-0">
                    <bdi>{r.query}</bdi><Badge variant="secondary">{num(r.count, isAr)}</Badge>
                  </div>
                ))}
              </CardContent></Card>
              <Card><CardContent className="space-y-2 p-4">
                <h3 className="font-medium">{isAr ? "في ارتفاع" : "Rising"}</h3>
                {d.rising.length === 0 && <p className="text-sm text-muted-foreground">{isAr ? "لا شيء." : "None."}</p>}
                {d.rising.map((r, i) => (
                  <div key={`${r.query}-${i}`} className="flex items-center justify-between gap-2 border-b py-1.5 text-sm last:border-0">
                    <bdi>{r.query}</bdi>
                    <span className="flex items-center gap-2">
                      <Badge variant={r.is_new ? "default" : "outline"}>
                        {r.is_new ? (isAr ? "جديد" : "New") : (isAr ? `+${num(r.change_pct ?? 0, true)}٪` : `+${r.change_pct}%`)}
                      </Badge>
                      <Badge variant="secondary">{num(r.count, isAr)}</Badge>
                    </span>
                  </div>
                ))}
              </CardContent></Card>
            </div>
          </>
        )}
      </StateBox>
    </section>
  );
}
