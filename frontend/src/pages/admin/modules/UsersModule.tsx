import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  addUserNote, getUserDetail, grantUserFeature, listUsers, removeUserFeatureGrant, resetUserMfa, userAction,
  type UserPage, type UserRow,
} from "@/services/adminPlane";
import { ReasonDialog, StateBox, errorText, useIsAr, when, word } from "./common";
import { SavedViewsBar } from "./SavedViewsBar";

interface Filters { search: string; role: string; is_active: string; ordering: string }
const EMPTY: Filters = { search: "", role: "", is_active: "", ordering: "-date_joined" };

function normalise(d: unknown): UserPage {
  if (Array.isArray(d)) return { count: d.length, next: null, previous: null, results: d as UserRow[] };
  const o = (d ?? {}) as Partial<UserPage>;
  return { count: o.count ?? o.results?.length ?? 0, next: o.next ?? null, previous: o.previous ?? null, results: o.results ?? [] };
}

function Detail({ id, onClose }: { id: number; onClose: () => void }) {
  const isAr = useIsAr();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "user", id], queryFn: () => getUserDetail(id) });
  const [ask, setAsk] = useState<null | { title: string; run: (reason: string) => Promise<unknown> }>(null);
  const [note, setNote] = useState("");
  const [feature, setFeature] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const d = q.data;
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["admin", "user", id] });
    qc.invalidateQueries({ queryKey: ["admin", "users"] });
  };

  return (
    <aside className="rounded-lg border p-4 space-y-4" aria-label={isAr ? "تفاصيل المستخدم" : "User detail"}>
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">{d?.overview.email ?? "…"}</h3>
        <Button size="sm" variant="ghost" onClick={onClose}>{isAr ? "إغلاق" : "Close"}</Button>
      </div>
      <StateBox loading={q.isLoading} error={q.error}>
        {d && (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap gap-2">
              <Badge variant="outline">{word(d.overview.role, isAr)}</Badge>
              <Badge variant={d.overview.is_active ? "outline" : "destructive"}>
                {d.overview.is_active ? (isAr ? "نشط" : "active") : (isAr ? "موقوف" : "suspended")}
              </Badge>
              {d.overview.admin_roles.map((r) => <Badge key={r}>{r}</Badge>)}
              <Badge variant="outline">{word("mfa", isAr)}: {d.overview.mfa.confirmed ? (isAr ? "مفعّل" : "on") : (isAr ? "غير مفعّل" : "off")}</Badge>
            </div>
            <p className="text-muted-foreground">
              {isAr ? "انضم" : "Joined"} {when(d.overview.date_joined)} · {isAr ? "آخر دخول" : "last sign-in"} {when(d.overview.last_login)} ·{" "}
              {isAr ? "جلسات نشطة" : "active sessions"} {d.sessions.active_refresh_tokens ?? "—"}
            </p>
            <div className="flex flex-wrap gap-2">
              {d.overview.is_active ? (
                <Button size="sm" variant="outline" onClick={() => setAsk({ title: isAr ? "إيقاف المستخدم" : "Suspend user", run: (r) => userAction(id, "suspend", r) })}>
                  {isAr ? "إيقاف" : "Suspend"}
                </Button>
              ) : (
                <Button size="sm" variant="outline" onClick={() => setAsk({ title: isAr ? "إعادة تفعيل" : "Reactivate user", run: (r) => userAction(id, "reactivate", r) })}>
                  {isAr ? "إعادة تفعيل" : "Reactivate"}
                </Button>
              )}
              {d.overview.mfa.enrolled && (
                <Button size="sm" variant="outline" onClick={() => setAsk({ title: isAr ? "إعادة ضبط المصادقة الثنائية" : "Reset two-step sign-in", run: (r) => resetUserMfa(id, r) })}>
                  {isAr ? "إعادة ضبط المصادقة الثنائية" : "Reset authenticator"}
                </Button>
              )}
              <Button size="sm" variant="outline" onClick={() => setAsk({ title: isAr ? "إرسال رابط إعادة كلمة المرور" : "Send password reset link", run: (r) => userAction(id, "password-reset", r) })}>
                {isAr ? "إرسال رابط كلمة المرور" : "Send reset link"}
              </Button>
            </div>

            <section>
              <h4 className="font-medium">{isAr ? "الطلبات والمدفوعات" : "Applications and payments"}</h4>
              <p>{isAr ? "طلبات التقديم" : "Applications"}: {d.applications.total ?? "—"}</p>
              {d.payments.orders.length === 0 ? <p className="text-muted-foreground">{isAr ? "لا مدفوعات." : "No orders."}</p> : (
                <ul>{d.payments.orders.map((o) => <li key={o.reference}>{o.reference}: {o.total / 100} {o.currency} ({o.status})</li>)}</ul>
              )}
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "الباقات" : "Plans"}</h4>
              {d.plans.length === 0 ? <p className="text-muted-foreground">—</p> : (
                <ul>{d.plans.map((p) => <li key={p.uuid}>{p.plan} · {p.status}</li>)}</ul>
              )}
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "منح الميزات" : "Feature grants"}</h4>
              <ul>
                {d.feature_grants.map((g) => (
                  <li key={g.id} className="flex items-center gap-2">
                    {g.feature}: {g.enabled ? "on" : "off"}
                    <Button size="sm" variant="ghost" onClick={() => setAsk({ title: isAr ? "إزالة المنح" : "Remove grant", run: (r) => removeUserFeatureGrant(id, g.id, r) })}>
                      {isAr ? "إزالة" : "Remove"}
                    </Button>
                  </li>
                ))}
              </ul>
              <div className="mt-2 flex gap-2">
                <Input className="h-8 w-44" aria-label={isAr ? "مفتاح الميزة" : "Feature key"} placeholder="rashid" value={feature} onChange={(e) => setFeature(e.target.value)} />
                {[true, false].map((on) => (
                  <Button key={String(on)} size="sm" variant="outline" disabled={!feature.trim()}
                    onClick={() => setAsk({ title: on ? (isAr ? "منح الميزة" : "Grant feature") : (isAr ? "حجب الميزة" : "Block feature"), run: (r) => grantUserFeature(id, { feature_key: feature.trim(), enabled: on, reason: r }) })}>
                    {on ? (isAr ? "منح" : "Grant") : (isAr ? "حجب" : "Block")}
                  </Button>
                ))}
              </div>
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "استخدام رشيد (بيانات وصفية فقط)" : "Rashid usage (metadata only)"}</h4>
              <p>{d.rashid_usage.length === 0 ? "—" : d.rashid_usage.map((r) => `${r.date}: ${r.tokens_used}`).join(" · ")}</p>
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "الموافقات" : "Consents"}</h4>
              <p>{d.consents.length === 0 ? "—" : d.consents.map((c) => `${c.purpose}: ${c.status}`).join(" · ")}</p>
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "ملاحظات" : "Notes"}</h4>
              <ul>{d.notes.map((n, i) => <li key={i} className="border-s-2 ps-2">{n.by}: {n.text}</li>)}</ul>
              <div className="mt-2 flex gap-2">
                <Input aria-label={isAr ? "ملاحظة" : "Note"} value={note} onChange={(e) => setNote(e.target.value)} />
                <Button size="sm" disabled={!note.trim()} onClick={async () => {
                  try { await addUserNote(id, note.trim()); setNote(""); refresh(); } catch (e) { setErr(errorText(e)); }
                }}>{isAr ? "إضافة" : "Add"}</Button>
              </div>
            </section>

            <section>
              <h4 className="font-medium">{isAr ? "سجل التدقيق" : "Audit"}</h4>
              <ul className="text-xs">{d.audit.map((a, i) => <li key={i}>{when(a.at)} · {a.actor} · {a.action} · {a.result}{a.reason ? ` · ${a.reason}` : ""}</li>)}</ul>
            </section>
          </div>
        )}
      </StateBox>
      {err && <p role="alert" className="text-sm text-destructive">{err}</p>}
      <ReasonDialog
        open={!!ask} title={ask?.title ?? ""} confirmLabel={isAr ? "تأكيد" : "Confirm"}
        onClose={() => setAsk(null)}
        onConfirm={async (reason) => { await ask?.run(reason); refresh(); }}
      />
    </aside>
  );
}

export default function UsersModule() {
  const isAr = useIsAr();
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [applied, setApplied] = useState<Filters>(EMPTY);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const [params] = useSearchParams();
  useEffect(() => {
    const id = Number(params.get("user"));
    if (id) setOpenId(id);
  }, [params]);

  const q = useQuery({
    queryKey: ["admin", "users", applied, page],
    queryFn: async () => normalise(await listUsers({ ...applied, page, page_size: 20 })),
  });
  const data = q.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / 20)) : 1;

  const applyView = (p: Record<string, unknown>) => {
    const v: Filters = {
      search: String(p.search ?? ""), role: String(p.role ?? ""),
      is_active: String(p.is_active ?? ""), ordering: String(p.ordering ?? EMPTY.ordering),
    };
    setFilters(v);
    setApplied(v);
    setPage(1);
  };

  return (
    <section aria-labelledby="users-h" className="space-y-4">
      <h2 id="users-h" className="text-lg font-semibold">{isAr ? "المستخدمون" : "Users"}</h2>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setPage(1); setApplied(filters); }}>
        <Input className="w-56" aria-label={isAr ? "بحث" : "Search"} placeholder={isAr ? "بريد أو اسم" : "Email or name"}
          value={filters.search} onChange={(e) => setFilters({ ...filters, search: e.target.value })} />
        <select aria-label="role" className="rounded-md border bg-background px-2 py-2 text-sm" value={filters.role}
          onChange={(e) => setFilters({ ...filters, role: e.target.value })}>
          <option value="">{isAr ? "كل الأدوار" : "All roles"}</option>
          {["jobseeker", "employer", "admin"].map((r) => <option key={r} value={r}>{word(r, isAr)}</option>)}
        </select>
        <select aria-label="state" className="rounded-md border bg-background px-2 py-2 text-sm" value={filters.is_active}
          onChange={(e) => setFilters({ ...filters, is_active: e.target.value })}>
          <option value="">{isAr ? "كل الحالات" : "All states"}</option>
          <option value="true">{isAr ? "نشط" : "Active"}</option>
          <option value="false">{isAr ? "موقوف" : "Suspended"}</option>
        </select>
        <select aria-label="ordering" className="rounded-md border bg-background px-2 py-2 text-sm" value={filters.ordering}
          onChange={(e) => setFilters({ ...filters, ordering: e.target.value })}>
          <option value="-date_joined">{isAr ? "الأحدث" : "Newest"}</option>
          <option value="date_joined">{isAr ? "الأقدم" : "Oldest"}</option>
          <option value="-last_login">{isAr ? "آخر دخول" : "Last sign-in"}</option>
          <option value="email">{word("email", isAr)}</option>
        </select>
        <Button type="submit">{isAr ? "بحث" : "Search"}</Button>
        <Button type="button" variant="outline" onClick={saveView}>{isAr ? "حفظ العرض" : "Save view"}</Button>
        {Object.keys(views).length > 0 && (
          <select aria-label={isAr ? "العروض المحفوظة" : "saved views"} className="rounded-md border bg-background px-2 py-2 text-sm" value=""
            onChange={(e) => { const v = views[e.target.value]; if (v) { setFilters(v); setApplied(v); setPage(1); } }}>
            <option value="">{isAr ? "العروض المحفوظة" : "Saved views"}</option>
            {Object.keys(views).map((n) => <option key={n}>{n}</option>)}
          </select>
        )}
      </form>
      <SavedViewsBar module="users" params={{ ...applied }} onApply={applyView} />

      <div className={openId ? "grid gap-4 lg:grid-cols-2" : ""}>
        <div>
          <StateBox loading={q.isLoading} error={q.error} empty={(data?.results.length ?? 0) === 0}
            emptyText={isAr ? "لا نتائج." : "No users match."}>
            <table className="w-full text-sm">
              <thead>
                <tr className="text-start text-muted-foreground">
                  <th className="p-2 text-start">{word("email", isAr)}</th><th className="p-2 text-start">{isAr ? "الدور" : "Role"}</th>
                  <th className="p-2 text-start">{isAr ? "الحالة" : "State"}</th><th className="p-2 text-start">{isAr ? "آخر دخول" : "Last sign-in"}</th>
                </tr>
              </thead>
              <tbody>
                {data?.results.map((u) => (
                  <tr key={u.id} className="border-t hover:bg-muted/50 cursor-pointer" onClick={() => setOpenId(u.id)}>
                    <td className="p-2">{u.email}</td><td className="p-2">{u.role}</td>
                    <td className="p-2">{u.is_active ? (isAr ? "نشط" : "active") : (isAr ? "موقوف" : "suspended")}</td>
                    <td className="p-2">{when(u.last_login)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </StateBox>
          <div className="mt-3 flex items-center gap-3 text-sm">
            <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>{isAr ? "السابق" : "Previous"}</Button>
            <span>{page} / {pages} · {data?.count ?? 0}</span>
            <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>{isAr ? "التالي" : "Next"}</Button>
          </div>
        </div>
        {openId !== null && <Detail id={openId} onClose={() => setOpenId(null)} />}
      </div>
    </section>
  );
}
