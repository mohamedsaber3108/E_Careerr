import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { decideApproval, listApprovals, type Approval } from "@/services/adminPlane";
import { BULK_MAX, bulkDecideApprovals } from "@/services/adminApprovalsBulk";
import { Input } from "@/components/ui/input";
import { ApprovalPreview } from "./ApprovalPreview";
import { Pager, ReasonDialog, StateBox, useIsAr, when, word } from "./common";

export default function ApprovalsModule() {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const [status, setStatus] = useState("pending");
  const [deciding, setDeciding] = useState<{ a: Approval; approve: boolean } | null>(null);
  const [page, setPage] = useState(1);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [ordering, setOrdering] = useState("-created_at");
  const [kind, setKind] = useState("");
  const [picked, setPicked] = useState<number[]>([]);
  const [bulk, setBulk] = useState<{ approve: boolean; all: boolean } | null>(null);
  const [outcome, setOutcome] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["admin", "approvals", status, page, search, ordering, kind],
    queryFn: () => listApprovals(status || undefined, { page, search, ordering, action: kind || undefined }),
  });
  const rows = q.data?.results ?? [];
  // Bulk decisions are for AI drafts of one type (the server refuses anything else).
  const pendingDrafts = rows.filter((r) => r.status === "pending" && r.ai_draft);
  const bulkKind = kind && pendingDrafts.length > 0 && pendingDrafts.every((r) => r.action === kind) ? kind : "";
  const allCount = status === "pending" && bulkKind ? Math.min(q.data?.count ?? 0, BULK_MAX) : 0;
  const toggle = (id: number) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));

  const decide = useMutation({
    mutationFn: ({ id, approve, note }: { id: number; approve: boolean; note: string }) =>
      decideApproval(id, approve, note),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin", "approvals"] });
      qc.invalidateQueries({ queryKey: ["admin", "summary"] });
    },
  });

  const KINDS: [string, string, string][] = [
    ["", "All types", "كل الأنواع"],
    ["job_summary.publish", "AI job summaries", "ملخصات الوظائف بالذكاء الاصطناعي"],
    ["skills.translate_ar", "AI Arabic skill names", "أسماء المهارات العربية بالذكاء الاصطناعي"],
    ["winback.send", "Win-back messages", "رسائل استعادة المستخدمين"],
  ];

  return (
    <section aria-labelledby="appr-h" className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <h2 id="appr-h" className="text-lg font-semibold">{isAr ? "صندوق الموافقات" : "Approvals inbox"}</h2>
        <select
          aria-label={isAr ? "الحالة" : "Status"} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}
          className="rounded-md border bg-background px-2 py-1 text-sm"
        >
          <option value="pending">{isAr ? "بانتظار القرار" : "Pending"}</option>
          <option value="executed">{isAr ? "نُفذت" : "Executed"}</option>
          <option value="rejected">{isAr ? "مرفوضة" : "Rejected"}</option>
          <option value="expired">{isAr ? "منتهية" : "Expired"}</option>
          <option value="failed">{isAr ? "فشلت" : "Failed"}</option>
          <option value="">{isAr ? "الكل" : "All"}</option>
        </select>
      </div>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setSearch(searchDraft.trim()); }}>
        <Input className="w-56" aria-label={isAr ? "بحث" : "Search"} placeholder={isAr ? "ملخص أو منفّذ" : "Summary or requester"}
          value={searchDraft} onChange={(e) => setSearchDraft(e.target.value)} />
        <select aria-label={isAr ? "الترتيب" : "Sort"} className="rounded-md border bg-background px-2 py-2 text-sm" value={ordering}
          onChange={(e) => { setOrdering(e.target.value); setPage(1); }}>
          <option value="-created_at">{isAr ? "الأحدث" : "Newest"}</option>
          <option value="created_at">{isAr ? "الأقدم" : "Oldest"}</option>
          <option value="expires_at">{isAr ? "ينتهي أولاً" : "Expires first"}</option>
          <option value="-risk">{isAr ? "الخطورة" : "Risk"}</option>
        </select>
        <select aria-label={isAr ? "النوع" : "Type"} className="rounded-md border bg-background px-2 py-2 text-sm" value={kind}
          onChange={(e) => { setKind(e.target.value); setPage(1); setPicked([]); }}>
          {KINDS.map(([v, en, ar]) => <option key={v} value={v}>{isAr ? ar : en}</option>)}
        </select>
        <Button type="submit" variant="outline">{isAr ? "بحث" : "Search"}</Button>
      </form>
      {outcome && <p role="status" className="text-sm">{outcome}</p>}
      {bulkKind && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/40 p-3 text-sm" aria-label={isAr ? "إجراءات جماعية" : "Bulk actions"}>
          <Button size="sm" variant="outline" onClick={() => setPicked(pendingDrafts.map((r) => r.id))}>
            {isAr ? "تحديد الصفحة" : "Select this page"}
          </Button>
          <Button size="sm" variant="ghost" disabled={picked.length === 0} onClick={() => setPicked([])}>
            {isAr ? "مسح التحديد" : "Clear"}
          </Button>
          <span className="text-muted-foreground">{isAr ? `${picked.length} محدد` : `${picked.length} selected`}</span>
          <span className="ms-auto flex flex-wrap gap-2">
            <Button size="sm" disabled={picked.length === 0} onClick={() => setBulk({ approve: true, all: false })}>
              {isAr ? "موافقة على المحدد" : "Approve selected"}
            </Button>
            <Button size="sm" variant="outline" disabled={picked.length === 0} onClick={() => setBulk({ approve: false, all: false })}>
              {isAr ? "رفض المحدد" : "Reject selected"}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setBulk({ approve: true, all: true })}>
              {isAr ? `موافقة على كل المعلّق (${allCount})` : `Approve all pending (${allCount})`}
            </Button>
            <Button size="sm" variant="outline" onClick={() => setBulk({ approve: false, all: true })}>
              {isAr ? `رفض كل المعلّق (${allCount})` : `Reject all pending (${allCount})`}
            </Button>
          </span>
        </div>
      )}
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا توجد طلبات." : "No requests."}>
        <ul className="space-y-3">
          {rows.map((a) => (
            <li key={a.id} className="rounded-lg border p-4 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                {bulkKind && a.status === "pending" && a.ai_draft && (
                  <input type="checkbox" checked={picked.includes(a.id)} onChange={() => toggle(a.id)}
                    aria-label={isAr ? `تحديد ${a.summary}` : `Select ${a.summary}`} />
                )}
                <Badge variant={a.risk === "high" ? "destructive" : "outline"}>{a.risk}</Badge>
                <Badge variant="outline">{word(a.status, isAr)}</Badge>
                {a.ai_draft && (
                  <Badge className="bg-primary/10 text-primary hover:bg-primary/10" variant="outline">
                    {isAr ? "مسودة ذكاء اصطناعي" : "AI draft"}
                  </Badge>
                )}
                <span className="font-medium">{a.summary}</span>
              </div>
              {a.ai_draft && (
                <p className="text-xs text-muted-foreground">
                  {isAr ? "كتبها الذكاء الاصطناعي. لا تظهر للعامة إلا بعد موافقتك مع ذكر السبب." : "Written by AI. It is not shown to the public until you approve it with a reason."}
                </p>
              )}
              {a.ai_draft && a.preview && <ApprovalPreview preview={a.preview} />}
              <p className="text-xs text-muted-foreground">
                {isAr ? "الطالب" : "Requested by"}: {a.requested_by || (a.ai_draft ? (isAr ? "ميزة ذكاء اصطناعي" : "AI feature") : "—")} · {when(a.created_at)} ·{" "}
                {isAr ? "ينتهي" : "expires"} {when(a.expires_at)}
              </p>
              {a.decision_note && <p className="text-xs">{a.decided_by}: {a.decision_note}</p>}
              {a.status === "pending" && (
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => setDeciding({ a, approve: true })}>{isAr ? "موافقة" : "Approve"}</Button>
                  <Button size="sm" variant="outline" onClick={() => setDeciding({ a, approve: false })}>
                    {isAr ? "رفض" : "Reject"}
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
        <Pager page={q.data?.page ?? page} totalPages={q.data?.total_pages ?? 1} count={q.data?.count} onPage={setPage} />
      </StateBox>
      <ReasonDialog
        open={bulk !== null}
        title={bulk?.approve ? (isAr ? "موافقة جماعية" : "Approve in bulk") : (isAr ? "رفض جماعي" : "Reject in bulk")}
        effect={bulk
          ? (isAr
            ? `${bulk.all ? allCount : picked.length} عنصراً. لكل عنصر سجل تدقيق خاص به، والسبب نفسه يُسجَّل في كل منها.`
            : `${bulk.all ? allCount : picked.length} item(s). Each gets its own audit row with this reason.`)
          : undefined}
        confirmLabel={bulk?.approve ? (isAr ? "موافقة" : "Approve") : (isAr ? "رفض" : "Reject")}
        onClose={() => setBulk(null)}
        onConfirm={async (note) => {
          if (!bulk || !bulkKind) return;
          const res = await bulkDecideApprovals(bulkKind, bulk.approve, note, bulk.all ? { all_pending: true } : { ids: picked });
          const refused = Object.values(res.refused).reduce((a, b) => a + b, 0);
          setOutcome(isAr
            ? `تم البت في ${res.decided} من ${res.requested}${refused ? `، وتعذّر ${refused}` : ""}.`
            : `Decided ${res.decided} of ${res.requested}${refused ? `, ${refused} could not be decided` : ""}.`);
          setPicked([]);
          qc.invalidateQueries({ queryKey: ["admin", "approvals"] });
          qc.invalidateQueries({ queryKey: ["admin", "summary"] });
        }}
      />
      <ReasonDialog
        open={!!deciding}
        title={deciding?.approve ? (isAr ? "الموافقة على الطلب" : "Approve request") : (isAr ? "رفض الطلب" : "Reject request")}
        confirmLabel={deciding?.approve ? (isAr ? "موافقة" : "Approve") : (isAr ? "رفض" : "Reject")}
        onClose={() => setDeciding(null)}
        onConfirm={async (note) => {
          if (deciding) await decide.mutateAsync({ id: deciding.a.id, approve: deciding.approve, note });
        }}
      />
    </section>
  );
}
