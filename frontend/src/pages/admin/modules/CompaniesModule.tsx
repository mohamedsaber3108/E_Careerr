import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  decideCompanyVerification, listCompanyVerifications, setCompanyActive,
  type CompanyVerification, type VerificationDecision, type VerificationState,
} from "@/services/adminCompanies";
import CompanyInsights from "./CompanyInsights";
import { Input } from "@/components/ui/input";
import { Pager, ReasonDialog, StateBox, useIsAr, when, word } from "./common";
import { RecordHistoryDialog } from "./RecordHistory";
import { SavedViewsBar } from "./SavedViewsBar";

const STATES: { id: VerificationState; en: string; ar: string }[] = [
  { id: "pending", en: "Pending", ar: "قيد المراجعة" },
  { id: "verified", en: "Verified", ar: "موثّقة" },
  { id: "rejected", en: "Rejected", ar: "مرفوضة" },
  { id: "all", en: "All", ar: "الكل" },
];

type Pending =
  | { kind: "decision"; row: CompanyVerification; decision: VerificationDecision }
  | { kind: "active"; row: CompanyVerification; active: boolean };

export default function CompaniesModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [state, setState] = useState<VerificationState>("pending");
  const [pending, setPending] = useState<Pending | null>(null);
  const [insights, setInsights] = useState<string | null>(null);
  const [history, setHistory] = useState<{ target: string; name: string } | null>(null);
  const [page, setPage] = useState(1);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [ordering, setOrdering] = useState("requested_at");
  const q = useQuery({
    queryKey: ["admin", "company-verifications", state, page, search, ordering],
    queryFn: () => listCompanyVerifications(state, { page, search, ordering }),
  });
  const rows = q.data?.results ?? [];

  const label = (d: VerificationDecision) =>
    d === "approve" ? (isAr ? "توثيق" : "Approve") : d === "reject" ? (isAr ? "رفض" : "Reject") : (isAr ? "سحب التوثيق" : "Revoke");

  const confirm = async (reason: string) => {
    if (!pending) return;
    if (pending.kind === "decision") await decideCompanyVerification(pending.row.id, pending.decision, reason);
    else await setCompanyActive(pending.row.company.uuid, pending.active, reason);
    await qc.invalidateQueries({ queryKey: ["admin", "company-verifications"] });
  };

  const title = !pending
    ? ""
    : pending.kind === "decision"
      ? `${label(pending.decision)}: ${pending.row.company.name}`
      : `${pending.active ? (isAr ? "إعادة تفعيل" : "Reactivate") : (isAr ? "تعليق" : "Suspend")}: ${pending.row.company.name}`;

  return (
    <section aria-labelledby="co-h" className="space-y-4">
      <h2 id="co-h" className="text-lg font-semibold">{isAr ? "الشركات وطلبات التوثيق" : "Companies and verification"}</h2>
      <SavedViewsBar module="companies" params={{ state }}
        onApply={(p) => { const s = String(p.state ?? "pending"); if (STATES.some((x) => x.id === s)) setState(s as VerificationState); }} />
      <div role="tablist" className="flex flex-wrap gap-2">
        {STATES.map((s) => (
          <Button key={s.id} role="tab" aria-selected={state === s.id} size="sm"
            variant={state === s.id ? "default" : "outline"} onClick={() => { setState(s.id); setPage(1); }}>
            {isAr ? s.ar : s.en}
          </Button>
        ))}
      </div>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(searchDraft.trim()); }}>
        <Input className="w-56" aria-label={isAr ? "بحث" : "Search"} placeholder={isAr ? "شركة أو بريد" : "Company or email"}
          value={searchDraft} onChange={(e) => setSearchDraft(e.target.value)} />
        <select aria-label={isAr ? "الترتيب" : "Sort"} className="rounded-md border bg-background px-2 py-2 text-sm" value={ordering}
          onChange={(e) => { setOrdering(e.target.value); setPage(1); }}>
          <option value="requested_at">{isAr ? "الأقدم طلباً" : "Oldest request"}</option>
          <option value="-requested_at">{isAr ? "الأحدث طلباً" : "Newest request"}</option>
          <option value="company">{isAr ? "اسم الشركة" : "Company name"}</option>
        </select>
        <Button type="submit" variant="outline">{isAr ? "بحث" : "Search"}</Button>
      </form>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد طلبات." : "No requests here."}>
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.id} className="space-y-2 rounded-lg border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <strong>{r.company.name}</strong>
                <Badge variant="outline">{word(r.state, isAr)}</Badge>
                {!r.company.is_active && <Badge variant="destructive">{isAr ? "معلّقة" : "Suspended"}</Badge>}
                {r.domain_email_match === true && <Badge variant="outline">{isAr ? "نطاق البريد مطابق" : "E-mail domain matches"}</Badge>}
                {r.domain_email_match === false && <Badge variant="destructive">{isAr ? "نطاق البريد غير مطابق" : "E-mail domain differs"}</Badge>}
              </div>
              <div className="text-xs text-muted-foreground">
                {r.employer.email} · {r.employer.job_title} · {r.company.domain || r.company.website || "—"} · {when(r.requested_at)}
              </div>
              {r.note && <p>{r.note}</p>}
              {r.decision_note && <p className="text-xs text-muted-foreground">{r.decision_note}</p>}
              <div className="flex flex-wrap gap-2">
                {r.state !== "verified" && (
                  <Button size="sm" onClick={() => setPending({ kind: "decision", row: r, decision: "approve" })}>{label("approve")}</Button>
                )}
                {r.state === "pending" && (
                  <Button size="sm" variant="outline" onClick={() => setPending({ kind: "decision", row: r, decision: "reject" })}>{label("reject")}</Button>
                )}
                {r.state === "verified" && (
                  <Button size="sm" variant="outline" onClick={() => setPending({ kind: "decision", row: r, decision: "revoke" })}>{label("revoke")}</Button>
                )}
                <Button size="sm" variant="outline" onClick={() => setPending({ kind: "active", row: r, active: !r.company.is_active })}>
                  {r.company.is_active ? (isAr ? "تعليق الشركة" : "Suspend company") : (isAr ? "إعادة تفعيل الشركة" : "Reactivate company")}
                </Button>
                <Button size="sm" variant="outline" onClick={() => setInsights(insights === r.company.uuid ? null : r.company.uuid)}>
                  {insights === r.company.uuid ? (isAr ? "إخفاء المؤشرات" : "Hide insights") : (isAr ? "مؤشرات الشركة" : "Company insights")}
                </Button>
                {r.company.id !== undefined && (
                  <Button size="sm" variant="outline" onClick={() => setHistory({ target: `company:${r.company.id}`, name: r.company.name })}>
                    {isAr ? "السجل" : "History"}
                  </Button>
                )}
              </div>
              {insights === r.company.uuid && <CompanyInsights uuid={r.company.uuid} />}
            </li>
          ))}
        </ul>
        <Pager page={q.data?.page ?? page} totalPages={q.data?.total_pages ?? 1} count={q.data?.count} onPage={setPage} />
      </StateBox>
      <RecordHistoryDialog target={history?.target ?? null} title={history?.name ?? ""} onClose={() => setHistory(null)} />
      <ReasonDialog
        open={pending !== null}
        title={title}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setPending(null)}
        onConfirm={confirm}
      />
    </section>
  );
}
