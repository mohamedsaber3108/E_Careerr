import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  getCandidate, listDropOffs, nudgeCandidate,
  type CandidateBrief, type DropOffFlag, type NudgeKind,
} from "@/services/adminCandidates";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

const FLAGS: { id: DropOffFlag; nudge: NudgeKind; en: string; ar: string }[] = [
  { id: "no_cv_3d", nudge: "no_cv", en: "No CV after 3 days", ar: "بلا سيرة ذاتية بعد 3 أيام" },
  { id: "no_apply_14d", nudge: "no_apply", en: "No application after 14 days", ar: "بلا تقديم بعد 14 يومًا" },
  { id: "inactive_30d", nudge: "inactive", en: "Inactive 30 days", ar: "غير نشط منذ 30 يومًا" },
];

function Detail({ id, isAr }: { id: number; isAr: boolean }) {
  const q = useQuery({ queryKey: ["admin", "candidate", id], queryFn: () => getCandidate(id) });
  const d = q.data;
  const na = isAr ? "غير متاح" : "Unavailable";
  return (
    <StateBox loading={q.isLoading} error={q.error} empty={!d} emptyText={na}>
      {d && (
        <dl className="grid gap-2 text-sm sm:grid-cols-2">
          <div>
            <dt className="font-medium">{isAr ? "الملف" : "Profile"}</dt>
            <dd>{d.profile ? `${d.profile.current_role || "—"} · ${d.profile.experience_years}y · ${d.profile.skills.length} ${isAr ? "مهارة" : "skills"}` : na}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "السيرة الذاتية" : "CV"}</dt>
            <dd>
              {d.profile ? `${d.profile.cv.has_file ? (isAr ? "مرفوعة" : "uploaded") : (isAr ? "لا يوجد ملف" : "no file")} · ${d.profile.cv.parse_status}` : na}
              {d.cv_versions ? ` · ${d.cv_versions.length} ${isAr ? "نسخة" : "versions"}` : ""}
            </dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "الطلبات" : "Applications"}</dt>
            <dd>{d.applications ? d.applications.total : na}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "تنبيهات الوظائف" : "Job alerts"}</dt>
            <dd>{d.alerts ? d.alerts.length : na}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "المقابلات التجريبية" : "Interview sessions"}</dt>
            <dd>{d.interviews ? d.interviews.length : na}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "درجة الموهبة" : "Talent score"}</dt>
            <dd>{d.talent_score ? d.talent_score.overall.toFixed(2) : "—"}</dd>
          </div>
          <div>
            <dt className="font-medium">{isAr ? "الأهداف المهنية" : "Career goals"}</dt>
            <dd>{d.goals ? d.goals.map((g) => g.title).join("، ") || "—" : na}</dd>
          </div>
        </dl>
      )}
    </StateBox>
  );
}

export default function CandidatesModule() {
  const isAr = useIsAr();
  const [flag, setFlag] = useState<DropOffFlag>("no_cv_3d");
  const [open, setOpen] = useState<number | null>(null);
  const [nudging, setNudging] = useState<CandidateBrief | null>(null);
  const q = useQuery({ queryKey: ["admin", "candidate-dropoffs", flag], queryFn: () => listDropOffs(flag) });
  const rows = q.data?.results ?? [];
  const cur = FLAGS.find((f) => f.id === flag)!;

  return (
    <section aria-labelledby="cand-h" className="space-y-4">
      <h2 id="cand-h" className="text-lg font-semibold">{isAr ? "المرشحون ومؤشرات التسرّب" : "Candidates and drop-offs"}</h2>
      <div role="tablist" className="flex flex-wrap gap-2">
        {FLAGS.map((f) => (
          <Button key={f.id} role="tab" aria-selected={flag === f.id} size="sm"
            variant={flag === f.id ? "default" : "outline"} onClick={() => { setFlag(f.id); setOpen(null); }}>
            {isAr ? f.ar : f.en}{q.data ? ` (${q.data.counts[f.id]})` : ""}
          </Button>
        ))}
      </div>
      <StateBox loading={q.isLoading} error={q.error} empty={rows.length === 0}
        emptyText={isAr ? "لا يوجد مرشحون في هذه القائمة." : "No candidates in this list."}>
        <ul className="space-y-2">
          {rows.map((r) => (
            <li key={r.id} className="space-y-2 rounded-lg border p-3 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <strong>{r.name || r.email}</strong>
                <Badge variant="outline">{r.email}</Badge>
              </div>
              <div className="text-xs text-muted-foreground">
                {isAr ? "انضم" : "Joined"} {when(r.joined_at)} · {isAr ? "آخر دخول" : "Last sign-in"} {when(r.last_login)}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setOpen(open === r.id ? null : r.id)}>
                  {open === r.id ? (isAr ? "إخفاء التفاصيل" : "Hide details") : (isAr ? "التفاصيل" : "Details")}
                </Button>
                <Button size="sm" onClick={() => setNudging(r)}>{isAr ? "إرسال تذكير" : "Send nudge"}</Button>
              </div>
              {open === r.id && <Detail id={r.id} isAr={isAr} />}
            </li>
          ))}
        </ul>
      </StateBox>
      <ReasonDialog
        open={nudging !== null}
        title={`${isAr ? "تذكير" : "Nudge"}: ${nudging?.email ?? ""}`}
        confirmLabel={isAr ? "تأكيد" : "Confirm"}
        effect={isAr ? "يُرسل إشعارًا داخل المنصة إلى المرشح (مرة كل 7 أيام لكل نوع)." : "Sends an in-app message to the candidate (once per kind every 7 days)."}
        onClose={() => setNudging(null)}
        onConfirm={async (reason) => { if (nudging) await nudgeCandidate(nudging.id, cur.nudge, reason); }}
      />
    </section>
  );
}
