import { useCallback, useEffect, useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { useTheme } from "@/hooks/use-theme";
import { ApiError } from "@/services/client";
import {
  fetchRoles, grantRole, revokeRole, searchAdminUsers,
  type AdminUserHit, type RolesOverview,
} from "@/services/roles";

/**
 * O19-11.2 / CAR-ADM-02: who holds which admin role, and (Super Admin only)
 * give or take a role with a reason. The server enforces every rule
 * (roles.manage, no self change, no super_admin/admin rows); this screen
 * only mirrors them and shows the server message on refusal.
 */

const T = {
  en: {
    title: "Admin roles",
    hint: "Roles decide what each admin can do. Super Admin and Admin come from the account itself and are not given here.",
    viewOnly: "You can see roles. Only a Super Admin can give or take them.",
    implicit: "From the account",
    rows: "Given roles",
    none: "No roles given yet.",
    user: "User",
    role: "Role",
    by: "Given by",
    reason: "Reason",
    revokeReason: "Reason for taking the role away",
    when: "Since",
    revoke: "Take away",
    confirmRevoke: "Confirm",
    cancel: "Cancel",
    grantTitle: "Give a role",
    findUser: "Find user by email",
    find: "Find",
    pickRole: "Choose a role",
    grant: "Give role",
    you: "you",
    selfBlocked: "You cannot change your own roles.",
    needReason: "Write a reason first.",
    forbidden: "You do not have permission to see admin roles (roles.view).",
    failed: "Could not load the roles.",
    retry: "Retry",
    done: "Saved.",
    superuser: "Super Admin (superuser)",
    userRole: "Admin (account role)",
  },
  ar: {
    title: "أدوار المشرفين",
    hint: "تحدد الأدوار ما يستطيع كل مشرف فعله. دورا المشرف الأعلى والمشرف يأتيان من الحساب نفسه ولا يُمنحان هنا.",
    viewOnly: "يمكنك عرض الأدوار. المشرف الأعلى وحده يستطيع منحها أو سحبها.",
    implicit: "من الحساب",
    rows: "الأدوار الممنوحة",
    none: "لم يُمنح أي دور بعد.",
    user: "المستخدم",
    role: "الدور",
    by: "منحه",
    reason: "السبب",
    revokeReason: "سبب سحب الدور",
    when: "منذ",
    revoke: "سحب الدور",
    confirmRevoke: "تأكيد",
    cancel: "إلغاء",
    grantTitle: "منح دور",
    findUser: "ابحث عن مستخدم بالبريد",
    find: "بحث",
    pickRole: "اختر دورًا",
    grant: "منح الدور",
    you: "أنت",
    selfBlocked: "لا يمكنك تغيير أدوارك بنفسك.",
    needReason: "اكتب السبب أولًا.",
    forbidden: "ليست لديك صلاحية عرض أدوار المشرفين (roles.view).",
    failed: "تعذّر تحميل الأدوار.",
    retry: "إعادة المحاولة",
    done: "تم الحفظ.",
    superuser: "المشرف الأعلى (حساب superuser)",
    userRole: "مشرف (دور الحساب)",
  },
};

function message(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  return fallback;
}

export function AdminRolesManager() {
  const { lang } = useTheme();
  const isAr = lang === "ar";
  const t = isAr ? T.ar : T.en;

  const [data, setData] = useState<RolesOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<"forbidden" | "failed" | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const [term, setTerm] = useState("");
  const [hits, setHits] = useState<AdminUserHit[]>([]);
  const [userId, setUserId] = useState<number | null>(null);
  const [role, setRole] = useState("");
  const [reason, setReason] = useState("");

  const [revoking, setRevoking] = useState<number | null>(null);
  const [revokeReason, setRevokeReason] = useState("");

  const load = useCallback(() => {
    setLoading(true);
    setLoadError(null);
    fetchRoles()
      .then((d) => {
        // An older or broken API reply must not crash the Users tab.
        if (!d || !Array.isArray(d.roles) || !Array.isArray(d.assignments) || !Array.isArray(d.implicit)) {
          setData(null);
          setLoadError("failed");
          return;
        }
        setData(d);
      })
      .catch((err: unknown) => {
        setData(null);
        const code = err instanceof ApiError ? err.status : 0;
        setLoadError(code === 401 || code === 403 ? "forbidden" : "failed");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const labelOf = (key: string) => data?.roles.find((r) => r.key === key)?.label ?? key;

  const find = async () => {
    if (term.trim().length < 2) return;
    try {
      setHits(await searchAdminUsers(term.trim()));
    } catch {
      setHits([]);
    }
  };

  const grant = async () => {
    if (!data || userId == null || !role) return;
    if (userId === data.me) {
      setNotice({ kind: "error", text: t.selfBlocked });
      return;
    }
    if (!reason.trim()) {
      setNotice({ kind: "error", text: t.needReason });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      await grantRole(userId, role, reason.trim());
      setNotice({ kind: "ok", text: t.done });
      setReason("");
      setRole("");
      load();
    } catch (err) {
      setNotice({ kind: "error", text: message(err, t.failed) });
    } finally {
      setBusy(false);
    }
  };

  const revoke = async (id: number) => {
    if (!revokeReason.trim()) {
      setNotice({ kind: "error", text: t.needReason });
      return;
    }
    setBusy(true);
    setNotice(null);
    try {
      await revokeRole(id, revokeReason.trim());
      setNotice({ kind: "ok", text: t.done });
      setRevoking(null);
      setRevokeReason("");
      load();
    } catch (err) {
      setNotice({ kind: "error", text: message(err, t.failed) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="space-y-4" dir={isAr ? "rtl" : "ltr"} aria-labelledby="admin-roles-title">
      <div className="flex items-center gap-3">
        <ShieldCheck className="h-5 w-5 text-primary" />
        <h2 id="admin-roles-title" className="text-heading-3">{t.title}</h2>
      </div>
      <p className="text-caption text-muted-foreground">{t.hint}</p>

      {loading && (
        <div className="flex justify-center py-6" aria-busy="true">
          <Loader2 className="h-5 w-5 animate-spin text-primary" />
        </div>
      )}

      {!loading && loadError && (
        <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 text-foreground p-4 space-y-2">
          <p>{t[loadError]}</p>
          {loadError === "failed" && <Button type="button" variant="outline" size="sm" onClick={load}>{t.retry}</Button>}
        </div>
      )}

      {notice && (
        <p role="status" className={notice.kind === "ok" ? "text-success text-caption" : "text-destructive text-caption"}>
          {notice.text}
        </p>
      )}

      {!loading && data && (
        <>
          {!data.can_manage && <p className="text-caption text-muted-foreground">{t.viewOnly}</p>}

          <Card><CardContent className="p-5 space-y-2">
            <h3 className="text-body font-medium">{t.implicit}</h3>
            <ul className="text-caption space-y-1">
              {data.implicit.map((h) => (
                <li key={`${h.source}-${h.user_id}`}>
                  <bdi>{h.user_email}</bdi> · {h.source === "is_superuser" ? t.superuser : t.userRole}
                  {h.user_id === data.me && <> ({t.you})</>}
                </li>
              ))}
            </ul>
          </CardContent></Card>

          <Card><CardContent className="p-5 space-y-3">
            <h3 className="text-body font-medium">{t.rows}</h3>
            {data.assignments.length === 0 ? (
              <p className="text-caption text-muted-foreground">{t.none}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-caption">
                  <thead><tr className="border-b">
                    <th scope="col" className="text-start p-2 font-medium">{t.user}</th>
                    <th scope="col" className="text-start p-2 font-medium">{t.role}</th>
                    <th scope="col" className="text-start p-2 font-medium">{t.by}</th>
                    <th scope="col" className="text-start p-2 font-medium">{t.reason}</th>
                    {data.can_manage && <th scope="col" className="p-2"><span className="sr-only">{t.revoke}</span></th>}
                  </tr></thead>
                  <tbody>
                    {data.assignments.map((a) => {
                      const self = a.user_id === data.me;
                      return (
                        <tr key={a.id} className="border-b last:border-0 align-top">
                          <td className="p-2"><bdi>{a.user_email}</bdi>{self && <> ({t.you})</>}</td>
                          <td className="p-2"><Badge variant="outline">{labelOf(a.role)}</Badge></td>
                          <td className="p-2"><bdi>{a.granted_by_email || "—"}</bdi></td>
                          <td className="p-2"><bdi>{a.reason || "—"}</bdi></td>
                          {data.can_manage && (
                            <td className="p-2">
                              {self ? (
                                <span className="text-muted-foreground">{t.selfBlocked}</span>
                              ) : revoking === a.id ? (
                                <div className="flex flex-col gap-2 min-w-[12rem]">
                                  <Input aria-label={t.revokeReason} value={revokeReason} onChange={(e) => setRevokeReason(e.target.value)} />
                                  <div className="flex gap-2">
                                    <Button type="button" size="sm" variant="destructive" disabled={busy} onClick={() => revoke(a.id)}>{t.confirmRevoke}</Button>
                                    <Button type="button" size="sm" variant="outline" onClick={() => { setRevoking(null); setRevokeReason(""); }}>{t.cancel}</Button>
                                  </div>
                                </div>
                              ) : (
                                <Button type="button" size="sm" variant="outline" onClick={() => { setRevoking(a.id); setRevokeReason(""); }}>{t.revoke}</Button>
                              )}
                            </td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent></Card>

          {data.can_manage && (
            <Card><CardContent className="p-5 space-y-3">
              <h3 className="text-body font-medium">{t.grantTitle}</h3>
              <div className="flex gap-2 max-w-lg">
                <Input aria-label={t.findUser} placeholder={t.findUser} value={term} onChange={(e) => setTerm(e.target.value)} />
                <Button type="button" variant="outline" onClick={find}>{t.find}</Button>
              </div>
              {hits.length > 0 && (
                <ul className="text-caption space-y-1" aria-label={t.user}>
                  {hits.map((u) => (
                    <li key={u.id}>
                      <label className="inline-flex items-center gap-2">
                        <input type="radio" name="role-target" checked={userId === u.id} disabled={u.id === data.me || u.is_active === false} onChange={() => setUserId(u.id)} />
                        <bdi>{u.email}</bdi>{u.id === data.me && <> ({t.you})</>}
                      </label>
                    </li>
                  ))}
                </ul>
              )}
              <label className="text-caption space-y-1 block max-w-lg">
                <span>{t.role}</span>
                <select className="flex h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground" value={role} onChange={(e) => setRole(e.target.value)}>
                  <option value="">{t.pickRole}</option>
                  {data.roles.filter((r) => r.grantable).map((r) => (
                    <option key={r.key} value={r.key}>{r.label}</option>
                  ))}
                </select>
              </label>
              <label className="text-caption space-y-1 block max-w-lg">
                <span>{t.reason}</span>
                <Input value={reason} onChange={(e) => setReason(e.target.value)} />
              </label>
              <Button type="button" disabled={busy || userId == null || !role} onClick={grant}>{t.grant}</Button>
            </CardContent></Card>
          )}
        </>
      )}
    </section>
  );
}
