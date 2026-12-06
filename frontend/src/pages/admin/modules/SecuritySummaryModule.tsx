import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { getSummaryRows, listSecuritySummaries, type SecuritySummary } from "@/services/adminOps";
import { StateBox, useIsAr, when } from "./common";

const RULE_AR: Record<string, string> = {
  failed_login_ip: "فشل تسجيل الدخول من عنوان واحد", denied_requests: "طلبات مرفوضة", mfa_lock: "قفل التحقق بخطوتين",
  mass_export: "تصدير كثير", admin_role_change: "تغيير أدوار الموظفين", kill_switch: "تغيير مفاتيح التشغيل",
  scraping_egress: "حركة جمع غير معتادة", coupon_guessing: "تخمين كوبونات", flag_config_change: "تغيير الإعدادات",
};

function Rows({ id, rule }: { id: number; rule: string }) {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "security-rows", id, rule], queryFn: () => getSummaryRows(id, rule) });
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={!q.data || q.data.rows.length === 0}
      emptyText={isAr ? "لا توجد سجلات." : "No rows."}>
      {q.data?.kind === "audit" && (
        <ul className="space-y-1 text-xs" dir="ltr">
          {q.data.rows.map((r) => (
            <li key={r.id} className="rounded border p-2">
              <code>{when(r.created_at)}</code> {r.actor_email || "-"} · {r.action} {r.target} · {r.result} {r.ip}
            </li>
          ))}
        </ul>
      )}
      {q.data?.kind === "scraper_runs" && (
        <ul className="space-y-1 text-xs" dir="ltr">
          {q.data.rows.map((r) => <li key={r.id} className="rounded border p-2">{r.source} · {r.fetched} pages · {when(r.started_at)}</li>)}
        </ul>
      )}
    </StateBox>
  );
}

function Summary({ s }: { s: SecuritySummary }) {
  const isAr = useIsAr();
  const [rule, setRule] = useState<string | null>(null);
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">{s.severity}</Badge>
        <span>{when(s.created_at)}</span>
        <span className="text-xs text-muted-foreground">{when(s.window_start)} → {when(s.window_end)}</span>
      </div>
      <ul className="space-y-1">
        {s.rules.map((r) => (
          <li key={r.rule}>
            <button type="button" aria-expanded={rule === r.rule} onClick={() => setRule(rule === r.rule ? null : r.rule)}
              className="flex w-full flex-wrap items-center gap-2 text-start">
              <Badge variant="outline">{r.severity}</Badge>
              <span className="font-medium">{isAr ? RULE_AR[r.rule] ?? r.rule : r.rule}</span>
              <span>{r.count}</span>
            </button>
            {r.lines.length > 0 && <ul className="ms-4 text-xs text-muted-foreground" dir="ltr">{r.lines.map((l) => <li key={l}>{l}</li>)}</ul>}
            {rule === r.rule && <div className="mt-2"><Rows id={s.id} rule={r.rule} /></div>}
          </li>
        ))}
      </ul>
    </li>
  );
}

export default function SecuritySummaryModule() {
  const isAr = useIsAr();
  const q = useQuery({ queryKey: ["admin", "security-summaries"], queryFn: listSecuritySummaries });
  const rows = q.data?.summaries ?? [];
  return (
    <section aria-labelledby="secsum-h" className="space-y-4">
      <h2 id="secsum-h" className="text-lg font-semibold">{isAr ? "ملخصات الأمان" : "Security summaries"}</h2>
      <p className="text-sm text-muted-foreground">
        {isAr ? "آخر ٣٠ ملخصاً. اضغط على قاعدة لرؤية سجلات التدقيق خلفها." : "The last 30 summaries. Select a rule to see the audit rows behind it."}
      </p>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد ملخصات بعد." : "No summaries yet."}>
        <ul className="space-y-2">{rows.map((s) => <Summary key={s.id} s={s} />)}</ul>
      </StateBox>
    </section>
  );
}
