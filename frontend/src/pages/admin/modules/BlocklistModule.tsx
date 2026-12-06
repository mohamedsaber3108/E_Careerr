import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import en from "@/i18n/en.json";
import ar from "@/i18n/ar.json";
import { getAdminMe } from "@/services/adminPlane";
import {
  addBlockedDomain, listBlockedDomains, setBlockedDomainActive, type BlockedDomainRow,
} from "@/services/adminBlocklist";
import { ApiError } from "@/services/client";
import { ReasonDialog, StateBox, useIsAr, when } from "./common";

const PAGE_SIZE = 25;
const fill = (text: string, vars: Record<string, string | number>) =>
  text.replace(/\{\{(\w+)\}\}/g, (_, k) => String(vars[k] ?? ""));
const selectClass = "rounded-md border bg-background px-2 py-2 text-sm";

/** Aggregator blocklist: search, filter, add with a category, switch off and on with a reason. */
export default function BlocklistModule() {
  const isAr = useIsAr();
  const t = (isAr ? ar : en).adminBlocklist;
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["admin", "me"], queryFn: getAdminMe });
  const canManage = !!me.data?.permissions.includes("sources.manage");

  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [active, setActive] = useState("");
  const [page, setPage] = useState(1);
  const params: Record<string, string> = { page: String(page), page_size: String(PAGE_SIZE) };
  if (q.trim()) params.q = q.trim();
  if (category) params.category = category;
  if (active) params.active = active;
  const list = useQuery({ queryKey: ["admin", "blocklist", params], queryFn: () => listBlockedDomains(params),
    placeholderData: keepPreviousData, // keep the category list while a new page or filter loads
  });
  const rows = list.data?.results ?? [];
  const pages = Math.max(Math.ceil((list.data?.count ?? 0) / PAGE_SIZE), 1);
  const catName = (c: string) => (t.categories as Record<string, string>)[c] ?? c;

  const [acting, setActing] = useState<BlockedDomainRow | null>(null);
  const [form, setForm] = useState({ domain: "", category: "Job aggregator", note: "", reason: "" });
  const [formError, setFormError] = useState("");
  const [added, setAdded] = useState(false);

  const explain = (e: unknown): string => {
    const errors = t.errors as Record<string, string>;
    if (e instanceof ApiError) {
      const code = (e.data as { errors?: { code?: string } } | undefined)?.errors?.code ?? "";
      if (code === "ats_conflict") {
        const host = /\(([^)]+)\)/.exec(e.message)?.[1] ?? "";
        return fill(errors.ats_conflict, { host });
      }
      if (errors[code]) return errors[code];
    }
    return errors.generic;
  };

  const add = useMutation({
    mutationFn: () => addBlockedDomain({ ...form, domain: form.domain.trim(), note: form.note.trim(), reason: form.reason.trim() }),
    onSuccess: () => {
      setFormError(""); setAdded(true);
      setForm({ domain: "", category: form.category, note: "", reason: "" });
      qc.invalidateQueries({ queryKey: ["admin", "blocklist"] });
    },
    onError: (e) => { setAdded(false); setFormError(explain(e)); },
  });

  return (
    <section aria-labelledby="blocklist-h" className="space-y-4">
      <div>
        <h2 id="blocklist-h" className="text-lg font-semibold">{t.title}</h2>
        <p className="text-sm text-muted-foreground">{t.intro}</p>
      </div>

      {canManage && (
        <form
          className="space-y-3 rounded-lg border p-4"
          aria-labelledby="blocklist-add-h"
          onSubmit={(e) => { e.preventDefault(); setAdded(false); add.mutate(); }}
        >
          <h3 id="blocklist-add-h" className="font-medium">{t.addTitle}</h3>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1 text-sm">
              <span>{t.domain}</span>
              <Input dir="ltr" value={form.domain} onChange={(e) => setForm({ ...form, domain: e.target.value })} aria-describedby="blocklist-domain-help" />
              <span id="blocklist-domain-help" className="block text-xs text-muted-foreground">{t.domainHelp}</span>
            </label>
            <label className="space-y-1 text-sm">
              <span>{t.category}</span>
              <select className={`${selectClass} w-full`} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
                {list.data?.categories.map((c) => <option key={c} value={c}>{catName(c)}</option>)}
              </select>
            </label>
            <label className="space-y-1 text-sm">
              <span>{t.noteLabel}</span>
              <Input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </label>
            <label className="space-y-1 text-sm">
              <span>{t.reasonLabel}</span>
              <Input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
            </label>
          </div>
          {formError && <p role="alert" className="rounded-md border border-destructive/50 p-2 text-sm text-destructive">{formError}</p>}
          {added && <p role="status" className="text-sm">{t.added}</p>}
          <Button type="submit" disabled={add.isPending || !form.domain.trim() || !form.reason.trim()}>{t.add}</Button>
        </form>
      )}

      <div className="flex flex-wrap items-end gap-3">
        <label className="space-y-1 text-sm">
          <span>{t.search}</span>
          <Input dir="ltr" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        </label>
        <label className="space-y-1 text-sm">
          <span>{t.filterCategory}</span>
          <select className={selectClass} value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }}>
            <option value="">{t.allCategories}</option>
            {list.data?.categories.map((c) => <option key={c} value={c}>{catName(c)}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-sm">
          <span>{t.status}</span>
          <select className={selectClass} value={active} onChange={(e) => { setActive(e.target.value); setPage(1); }}>
            <option value="">{t.allStates}</option>
            <option value="1">{t.active}</option>
            <option value="0">{t.inactive}</option>
          </select>
        </label>
      </div>

      <StateBox loading={list.isLoading} error={list.error} empty={rows.length === 0} emptyText={t.empty}>
        <ul className="space-y-2" aria-label={t.title}>
          {rows.map((r) => (
            <li key={r.uuid} className="rounded-lg border p-3 space-y-1" data-testid="blocklist-row">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-sm font-medium" dir="ltr">{r.domain}</span>
                {r.wildcard && <Badge variant="outline">{t.wildcard}</Badge>}
                <Badge variant="outline">{catName(r.category)}</Badge>
                <Badge variant={r.is_active ? "secondary" : "outline"}>{r.is_active ? t.active : t.inactive}</Badge>
              </div>
              {r.note && <p className="text-sm">{r.note}</p>}
              {r.last_action && (
                <p className="text-xs text-muted-foreground">
                  {t.lastChange}: {(t.actions as Record<string, string>)[r.last_action]} {fill(t.by, { who: r.last_by || "—" })} · {when(r.last_at, isAr)}
                  {r.last_reason ? ` · ${r.last_reason}` : ""}
                </p>
              )}
              {canManage && (
                <Button size="sm" variant="outline" onClick={() => setActing(r)}>
                  {r.is_active ? t.deactivate : t.activate}
                </Button>
              )}
            </li>
          ))}
        </ul>
        <div className="flex items-center justify-between gap-2 pt-2 text-sm">
          <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t.previous}</Button>
          <span>{fill(t.page, { page, pages })}</span>
          <Button size="sm" variant="outline" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t.next}</Button>
        </div>
      </StateBox>

      <ReasonDialog
        open={!!acting}
        title={acting ? fill(acting.is_active ? t.deactivateTitle : t.activateTitle, { domain: acting.domain }) : ""}
        effect={acting ? (acting.is_active ? t.deactivateEffect : t.activateEffect) : ""}
        confirmLabel={acting ? (acting.is_active ? t.deactivate : t.activate) : ""}
        onClose={() => setActing(null)}
        onConfirm={async (reason) => {
          if (!acting) return;
          try {
            await setBlockedDomainActive(acting.uuid, !acting.is_active, reason);
          } catch (e) {
            throw new Error(explain(e));
          }
          qc.invalidateQueries({ queryKey: ["admin", "blocklist"] });
        }}
      />
    </section>
  );
}
